"""Phase 4C.3: guarded channel status transitions for the local dynamic runtime."""
import argparse
import ast
import re
from pathlib import Path

SERVICE = '''    def set_status(self, token, channel_id, *, status, version, webhook_confirmed, runtime_allowed):
        from sqlalchemy import func
        from models import Appointment
        from core.platform_channel_status import channel_version, transition_problem
        from core.platform_channel_check import configuration
        from repositories.postgres.channel_circuit_repository import ChannelCircuitRepository
        if status not in ('active', 'inactive') or webhook_confirmed not in ('yes','no'):
            raise ValueError('Invalid status transition')

        def validate(channel):
            if channel is None:
                raise PlatformNotFound()
            if channel_version(channel) != version:
                raise LifecycleConflict('channel_changed')
            problem = transition_problem(channel.status, status, runtime_allowed=runtime_allowed,
                                         webhook_confirmed=webhook_confirmed)
            if problem:
                raise LifecycleConflict(problem)
            if channel.provider != 'whapi':
                raise LifecycleConflict('unsupported_transition')

        # Authorization and optimistic snapshot before read-only provider I/O.
        with self.factory() as session:
            AuthorizationService(session, token).require_superadmin()
            channel = ChannelRepository(session).get_by_id(channel_id)
            validate(channel)
            already = channel.status == status
        if status == 'active' and not already:
            result = self.check_configuration(token, channel_id)
            if not result.get('configuration_verified'):
                raise LifecycleConflict('configuration_not_verified')

        def assignments(session):
            return list(session.execute(select(SalonChannel.salon_id, Salon.tenant_id)
                .join(Salon, Salon.id == SalonChannel.salon_id)
                .where(SalonChannel.channel_id == channel_id, SalonChannel.is_active.is_(True))
                .order_by(SalonChannel.salon_id)))

        with self.factory.begin() as session:
            actor = _lock_actor(session, token).require_superadmin()
            # Follow tenant -> channel lock order shared by salon lifecycle/linking.
            before = assignments(session)
            for tenant_id in sorted({row.tenant_id for row in before}):
                if not lifecycle_try_exclusive(session, 'tenant', tenant_id):
                    raise LifecycleConflict('scope_busy')
            if not lifecycle_try_exclusive(session, 'channel', channel_id):
                raise LifecycleConflict('scope_busy')
            if before != assignments(session):
                raise LifecycleConflict('scope_busy')
            repo = ChannelRepository(session)
            channel = repo.get_by_id(channel_id, lock=True)
            validate(channel)
            if channel.status == status:
                return dict(id=str(channel_id), status=status, version=version, changed=False)
            if status == 'active':
                # The earlier network check never holds DB locks. Revalidate local
                # credentials and peer independence inside the final transaction.
                if not lifecycle_try_exclusive(session, 'channel', UUID(int=0)):
                    raise LifecycleConflict('scope_busy')
                _, checks = configuration(channel, repo.list_all(active_only=False))
                if any(checks[key] != 'ok' for key in ('token','webhook_secret','independent_credentials')):
                    raise LifecycleConflict('configuration_not_verified')
                if ChannelCircuitRepository(session).is_blocked(channel_id):
                    raise LifecycleConflict('channel_circuit_blocked')
            else:
                salons = [row.salon_id for row in before]
                if salons and session.scalar(select(Appointment.id).where(
                        Appointment.salon_id.in_(salons), Appointment.status == 'confirmed',
                        Appointment.ends_at > func.clock_timestamp()).limit(1)) is not None:
                    raise LifecycleConflict('upcoming_appointments')
            # Protect both directions from old or in-flight messages. Never
            # delete/requeue an ambiguous provider outcome or cancel bookings.
            if session.scalar(select(OutboundMessage.id).where(OutboundMessage.channel_id == channel_id,
                    OutboundMessage.status.in_(('pending','sending'))).limit(1)) is not None:
                raise LifecycleConflict('channel_outbox_busy')
            channel.status = status
            channel.updated_at = session.scalar(select(func.clock_timestamp()))
            audit(session, actor, 'channel', channel_id,
                  'channel_activated' if status == 'active' else 'channel_deactivated')
            session.flush()
            return dict(id=str(channel_id), status=status, version=channel_version(channel), changed=True)

'''
ROUTE = '''    @router.post('/{channel_id}/status')
    async def set_status(channel_id: UUID, request: Request):
        require_origin(request, origins)
        body = await read_payload(request, ('status', 'version', 'webhook_confirmed'))
        runtime = getattr(request.app.state, 'dynamic_channel_runtime', None)
        task = getattr(request.app.state, 'worker_task', None)
        allowed = bool(runtime is not None and runtime.scan_ok and task is not None
                       and not task.done() and channel_id in runtime.ids)
        return await invoke(service.set_status, request, channel_id, runtime_allowed=allowed, **body)

'''
JS_REASONS = "runtime_not_allowed:'Kanal nije dopušten u aktivnom dinamičkom runtimeu. Provjerite backend konfiguraciju i ponovno učitajte popis.',unsupported_transition:'Ova promjena statusa nije dopuštena. Suspendirani kanal zahtijeva zaseban postupak.',webhook_confirmation_required:'Potvrdite da je webhook konfiguriran u Whapiju.',channel_changed:'Kanal je promijenjen. Zatvorite modal i osvježite popis.',configuration_not_verified:'Konfiguracija nije potvrđena. Provjerite token, webhook secret, ID i broj.',channel_circuit_blocked:'Kanal je blokiran sigurnosnim circuit breakerom. Aktivacija ne zaobilazi zaštitu.',upcoming_appointments:'Povezani saloni imaju potvrđene termine koji još nisu završili. Kanal nije deaktiviran.',"
JS_ACTION = '''  function openStatus(c){setEditor({...c,statusChange:true});setWebhookConfirmed(false);setNotice('');setFormError('');}
  async function saveStatus(e){e.preventDefault();if(lock.current||checkLock.current||!editor?.statusChange)return;const desired=editor.status==='active'?'inactive':'active';if(desired==='active'&&!webhookConfirmed)return;lock.current=true;setBusy(true);setFormError('');try{await request(`${base}/${encodeURIComponent(editor.id)}/status`,{body:{status:desired,version:editor.version,webhook_confirmed:webhookConfirmed?'yes':'no'}});if(mounted.current){setEditor(null);setChecks(old=>({...old,[editor.id]:null}));setCheckErrors(old=>({...old,[editor.id]:''}));setNotice(desired==='active'?'Kanal je aktiviran. Supervisor će pokrenuti worker.':'Kanal je deaktiviran. Worker će dovršiti zaustavljanje.');setRevision(v=>v+1);}}catch(e){if(mounted.current){if(e.status===401)onLogout();else setFormError(e.message);}}finally{lock.current=false;if(mounted.current)setBusy(false);}}
'''
JS_BUTTON = '''<div className={ui.section}><div className={ui.sectionHeading}><strong>Status kanala</strong></div>{c.status==='suspended'?<p className={ui.hint}>Suspendirani kanal zahtijeva zaseban postupak.</p>:<><div className={ui.cardActions}><button type="button" className={c.status==='inactive'?styles.primary:ui.deactivate} disabled={!c.runtime||!c.version||!!checking||busy||loading} onClick={()=>openStatus(c)}>{c.status==='active'?'Deaktiviraj kanal':'Aktiviraj kanal'}</button></div>{!c.runtime&&<p className={ui.hint}>Promjena statusa dostupna je samo za kanale dopuštene u dinamičkom runtimeu.</p>}</>}</div>'''
JS_FORM = '''<form className={styles.form} onSubmit={saveStatus}><h2 id="channel-link-title">{editor.status==='active'?'Deaktiviraj WhatsApp kanal':'Aktiviraj WhatsApp kanal'}</h2><p>{editor.name} · {editor.phone_number}</p>{editor.status==='active'?<><p className={ui.statusWarning}>Bot neće primati nove rezervacije ni odgovarati na ovom broju za sve povezane salone. Njihovi računi i postojeće veze ostaju nepromijenjeni.</p><p>Sustav neće deaktivirati kanal s potvrđenim terminima koji nisu završili ili porukama na čekanju/slanju. Whapi pretplata se ne otkazuje.</p></>:<><p>Backend ponovno provjerava token, secret, Whapi autorizaciju, ID i broj. Postojeće sigurnosne blokade ostaju na snazi.</p><label className={ui.webhookConfirm}><input type="checkbox" checked={webhookConfirmed} disabled={busy} onChange={e=>setWebhookConfirmed(e.target.checked)}/>Webhook URL i secret postavljeni su u Whapiju.</label><p>Ovo je ručna potvrda konfiguracije, ne dokaz isporuke webhooka. Nakon aktivacije testiraj stvarnu poruku.</p></>}{formError&&<p role="alert" className={styles.error}>{formError}</p>}<div className={styles.actions}><button type="button" disabled={busy} onClick={close}>Odustani</button><button type="submit" className={editor.status==='active'?ui.deactivate:styles.primary} disabled={busy||(editor.status==='inactive'&&!webhookConfirmed)}>{busy?'Provjera i spremanje…':editor.status==='active'?'Potvrdi deaktivaciju':'Potvrdi aktivaciju'}</button></div></form>'''
CSS = '''/* Phase 4C.3 channel lifecycle */
.deactivate { color:#ffc7c3!important; border-color:#68413d!important; background:#2b1b1a!important; }
.deactivate:disabled { opacity:.5; cursor:not-allowed; }
.statusWarning { color:#ffc7c3; background:#2b1b1a; border:1px solid #68413d; padding:12px; border-radius:10px; overflow-wrap:anywhere; }
.webhookConfirm { display:flex!important; align-items:flex-start; gap:10px; line-height:1.5; }
.webhookConfirm input[type=checkbox] { width:20px!important; height:20px; flex:0 0 20px; margin:2px 0 0; accent-color:#4ade80; }
'''
PATCHES = {
    'backend/services/postgres/admin/platform_channels.py': [
        ('from core.platform_channel_policy import validate_channel_draft, channel_setup_names', 'from core.platform_channel_policy import validate_channel_draft, channel_setup_names\nfrom core.platform_channel_status import channel_version'),
        ("                             salons=[], previously_assigned=False) for c in channel_rows]", "                             salons=[], previously_assigned=False, version=channel_version(c)) for c in channel_rows]"),
        ('    def link(self, token, channel_id, salon_id):', SERVICE+'    def link(self, token, channel_id, salon_id):')],
    'backend/api/admin/platform_channels_router.py': [("    @router.post('/{channel_id}/link')", ROUTE+"    @router.post('/{channel_id}/link')")],
    'backend/services/postgres/messaging/webhook_processor.py': [
        ('from sqlalchemy.orm import Session', 'from sqlalchemy.orm import Session\nfrom core.platform_lifecycle_lock import lifecycle_shared'),
        ('        with self.session_factory.begin() as session:\n\n            current_channel = self._load_channel(', "        with self.session_factory.begin() as session:\n\n            # Fence status transitions before reading channel availability.\n            lifecycle_shared(session, 'channel', channel.id)\n            current_channel = self._load_channel(")],
    'frontend/src/features/superadmin/ChannelsPage.jsx': [
        ('const reasons={', 'const reasons={'+JS_REASONS),
        ('  const checkLock=useRef(false);', '  const [webhookConfirmed,setWebhookConfirmed]=useState(false);\n  const checkLock=useRef(false);'),
        ('  function open(c)', JS_ACTION+'  function open(c)'),
        ('    </article>;})}</div>', '    '+JS_BUTTON+'\n    </article>;})}</div>'),
        ('{editor.create?', '{editor.statusChange?'+JS_FORM+':editor.create?')],
}


def replace(s, old, new, rel):
    if s.count(new) == 1:
        return s
    if rel != 'frontend/src/features/superadmin/ChannelsPage.jsx':
        if s.count(old) == 1:
            return s.replace(old, new, 1)
        raise ValueError(f'Unexpected source {rel}: {old[:100]!r}')

    # Permit formatting-only differences in the JSX anchors. Preserve the
    # original text instead of replacing the complete component. Reject
    # ambiguous matches or partially customized lifecycle additions.
    if old == 'const reasons={':
        inserted = JS_REASONS
        pattern = r'(?m)^[ \t]*const\s+reasons\s*=\s*\{'
        apply = lambda m: m.group(0) + inserted
        marker = r'\bruntime_not_allowed\s*:'
    elif old == '  const checkLock=useRef(false);':
        inserted = 'const [webhookConfirmed,setWebhookConfirmed]=useState(false);'
        pattern = r'(?m)^([ \t]*)const[ \t]+checkLock[ \t]*=[ \t]*useRef[ \t]*\([ \t]*false[ \t]*\)[ \t]*;?'
        apply = lambda m: m.group(1) + inserted + '\n' + m.group(0)
        marker = r'\bconst\s*\[\s*webhookConfirmed\s*,'
    elif old == '  function open(c)':
        inserted = JS_ACTION
        pattern = r'(?m)^[ \t]*function[ \t]+open[ \t]*\([ \t]*c[ \t]*\)'
        apply = lambda m: inserted + m.group(0)
        marker = r'\bfunction\s+openStatus\s*\('
    elif old == '    </article>;})}</div>':
        inserted = JS_BUTTON
        pattern = r'</article\s*>'
        apply = lambda m: '\n    ' + inserted + '\n    ' + m.group(0)
        marker = r'onClick\s*=\s*\{\s*\(\s*\)\s*=>\s*openStatus\('
    elif old == '{editor.create?':
        inserted = JS_FORM
        pattern = r'\{\s*editor\s*\.\s*create\s*\?'
        apply = lambda m: '{editor.statusChange?' + inserted + ':' + m.group(0)[1:]
        marker = r'\beditor\s*\.\s*statusChange\s*\?'
    else:
        raise ValueError(f'Unexpected source {rel}: {old[:100]!r}')
    if s.count(inserted) == 1:
        return s
    if re.search(marker, s):
        raise ValueError(f'Existing customized lifecycle code in {rel}: {old[:100]!r}')
    if s.count(old) == 1:
        return s.replace(old, new, 1)
    matches = list(re.finditer(pattern, s))
    if len(matches) != 1:
        raise ValueError(f'Unexpected source {rel}: {old[:100]!r} (format-tolerant matches: {len(matches)}). Send the current ChannelsPage.jsx.')
    m = matches[0]
    return s[:m.start()] + apply(m) + s[m.end():]


def prepare(root, payload):
    plan = {}
    required = root/'backend/services/postgres/runtime/dynamic_channel_runtime.py'
    if not required.is_file() or 'class DynamicSupervisor:' not in required.read_text(encoding='utf-8'):
        raise ValueError('Install Phase 4C.2 first')
    for rel,pairs in PATCHES.items():
        path=root/rel
        original=path.read_text(encoding='utf-8'); s=original
        for old,new in pairs:
            s=replace(s,old,new,rel)
        if s!=original:plan[path]=s
    path=root/'frontend/src/features/superadmin/ChannelsPage.module.css'
    original=path.read_text(encoding='utf-8')
    if CSS not in original:
        if '/* Phase 4C.3 channel lifecycle */' in original:
            raise ValueError('Existing lifecycle CSS is customized; refusing to overwrite')
        plan[path]=original.rstrip()+'\n\n'+CSS
    files=[p for p in payload.rglob('*') if p.is_file() and p.suffix in {'.py','.jsx'}]
    if len(files)!=4:raise ValueError('Extract the whole ZIP')
    for src in files:
        path=root/src.relative_to(payload); value=src.read_text(encoding='utf-8')
        if path.exists():
            if path.read_text(encoding='utf-8')!=value:raise ValueError(f'Refusing to overwrite {path}')
        else:plan[path]=value
    for path,value in plan.items():
        if path.suffix=='.py':ast.parse(value)
    return plan


def main():
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--check',action='store_true');parser.add_argument('--root',default='.')
    args=parser.parse_args();root=Path(args.root).resolve()
    try:
        plan=prepare(root,Path(__file__).resolve().parent/'phase4c3_payload')
        print('Check passed. Files to update:',len(plan))
        for path,value in plan.items():
            print(path.relative_to(root))
            if not args.check:
                path.parent.mkdir(parents=True,exist_ok=True)
                if path.exists():
                    backup=path.with_name(path.name+'.phase4c3.bak')
                    if not backup.exists():backup.write_bytes(path.read_bytes())
                path.write_text(value,encoding='utf-8')
    except (OSError,ValueError,SyntaxError) as exc:
        raise SystemExit(f'Stopped: {exc}')

if __name__=='__main__':main()
