"""Read-only workspace directory. The browser never determines authorization."""
from sqlalchemy import select
from models import Tenant, Salon, Employee
from services.auth.authorization_service import AuthorizationService


class WorkspaceService:
    def __init__(self, session_factory):
        self.factory = session_factory

    def list_workspaces(self, token):
        with self.factory() as session:
            principal = AuthorizationService(session, token).require_authenticated()
            if principal.is_super_admin:
                return {"is_super_admin": True, "workspaces": []}
            owners = {m.tenant_id for m in principal.memberships if m.role == 'owner'
                      and m.salon_id is None and m.employee_id is None}
            workers = {(m.tenant_id, m.salon_id, m.employee_id) for m in principal.memberships
                       if m.role == 'employee' and m.salon_id is not None and m.employee_id is not None
                       and m.tenant_id not in owners}
            base = select(Tenant.id, Tenant.name, Salon.id, Salon.name).join(
                Salon, Salon.tenant_id == Tenant.id).where(
                Tenant.status == 'active', Salon.is_active.is_(True))
            result = []
            if owners:
                for tid, tname, sid, sname in session.execute(base.where(Tenant.id.in_(owners))):
                    result.append(self._row(tid, tname, sid, sname, 'owner'))
            if workers:
                from sqlalchemy import tuple_
                query = base.add_columns(Employee.id, Employee.name).join(
                    Employee, Employee.salon_id == Salon.id).where(Employee.is_active.is_(True),
                    tuple_(Tenant.id, Salon.id, Employee.id).in_(workers))
                for tid, tname, sid, sname, eid, ename in session.execute(query):
                    result.append(self._row(tid, tname, sid, sname, 'employee', eid, ename))
            result.sort(key=lambda w: (w['tenant_name'].casefold(), w['salon_name'].casefold(),
                                      w['employee_name'] or '', w['salon_id'], w['employee_id'] or ''))
            return {"is_super_admin": False, "workspaces": result}

    @staticmethod
    def _row(tid, tname, sid, sname, role, eid=None, ename=None):
        return {"tenant_id": str(tid), "tenant_name": tname, "salon_id": str(sid),
                "salon_name": sname, "role": role, "employee_id": str(eid) if eid else None,
                "employee_name": ename}
