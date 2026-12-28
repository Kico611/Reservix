const item = (id, label, icon, description) => ({id, label, icon, description});
const profile = item('profile', 'Moj profil', 'user', 'Podaci vašeg korisničkog računa.');
const overview = item('dashboard', 'Pregled', 'dashboard', 'Pregled dnevnog poslovanja.');
const calendar = item('calendar', 'Kalendar', 'calendar', 'Dnevni i tjedni raspored termina.');
const bookings = item('appointments', 'Rezervacije', 'booking', 'Upravljanje rezervacijama.');
const hours = item('working-hours', 'Radno vrijeme', 'clock', 'Radno vrijeme i iznimke.');
const ownerMenu = [overview, calendar, bookings, item('employees','Zaposlenici','users','Upravljanje zaposlenicima i njihovim računima.'), item('services','Usluge','scissors','Cijene, trajanje i dodjela usluga.'), hours, item('customers','Klijenti','contact','Klijenti i povijest posjeta.'), item('analytics','Statistika','chart','Pokazatelji poslovanja.'), item('settings','Postavke','settings','Postavke salona i podsjetnika.'), profile];
const employeeMenu = [overview, calendar, bookings, hours, profile];
const platformMenu = [item('dashboard','Pregled sustava','dashboard','Operativni pregled platforme.'), item('tenants','Poslovni subjekti','building','Poslovni subjekti i saloni.'), item('accounts','Korisnički računi','users','Vlasnici i korisnički računi.'), item('channels','WhatsApp kanali','channel','Kanali, povezivanje i status.'), item('subscriptions','Paketi i pretplate','card','Planovi i evidencija pretplata.'), item('monitoring','Monitoring','activity','Zdravlje kanala i upozorenja.'), item('outbox','Poruke','message','Outbox i isporuka poruka.'), item('maintenance','Održavanje','settings','Stanje pozadinskih poslova.'), item('audit','Audit log','shield','Povijest sigurnosnih akcija.'), profile];
export function navigationFor(role) {
  if (role === 'superadmin') return platformMenu;
  if (role === 'owner') return ownerMenu;
  if (role === 'employee') return employeeMenu;
  return [profile];
}
export function workspaceKey(w) { return [w.tenant_id,w.salon_id,w.role,w.employee_id || ''].join(':'); }
export function selectWorkspace(directory, selectedKey) {
  if (directory.is_super_admin) return null;
  return directory.workspaces.find(w => workspaceKey(w) === selectedKey) || directory.workspaces[0] || null;
}
export function roleFor(directory, workspace) {
  return directory.is_super_admin ? 'superadmin' : workspace?.role || 'unassigned';
}
export function roleLabel(role) { return ({superadmin:'Superadmin',owner:'Vlasnik',employee:'Zaposlenik',unassigned:'Bez pristupa'})[role] || 'Bez pristupa'; }
