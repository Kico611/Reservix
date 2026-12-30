"""Owner-scoped salon settings. Serialize edits; never rewrite existing bookings."""
import hashlib,json
from sqlalchemy import select, func
from models import Salon, Service, Employee, EmployeeService, Appointment
from models.reminder import SalonReminderSettings
from services.auth.authorization_service import AuthorizationService, AccessDenied
from services.auth.account_service import _lock_actor
from services.postgres.admin.settings_policy import clean_settings

class SettingsConflict(Exception):pass
class CurrencyConflict(SettingsConflict):pass

class SettingsService:
    def __init__(self,factory):self.factory=factory
    @staticmethod
    def _salon(session,tenant_id,salon_id,lock=False):
        stmt=select(Salon).where(Salon.id==salon_id,Salon.tenant_id==tenant_id,Salon.is_active.is_(True)).execution_options(populate_existing=True)
        if lock:stmt=stmt.with_for_update(of=Salon,key_share=True)
        row=session.scalar(stmt)
        if row is None:raise AccessDenied('Access denied')
        return row
    @staticmethod
    def _snapshot(session,salon):
        settings=session.get(SalonReminderSettings,salon.id,populate_existing=True)
        value={'name':salon.name,'city':salon.city,'address':salon.address,'country':salon.country,'currency':salon.currency,'timezone':salon.timezone,
               'reminder_enabled':bool(settings.enabled) if settings else False,'lead_minutes':settings.lead_minutes if settings else 1440}
        value['version']=hashlib.sha256(json.dumps(value,sort_keys=True,ensure_ascii=True).encode()).hexdigest()
        return value
    def get(self,token,tenant_id,salon_id):
        with self.factory() as session:
            AuthorizationService(session,token).require_salon_management(tenant_id,salon_id)
            return self._snapshot(session,self._salon(session,tenant_id,salon_id))
    def update(self,token,tenant_id,salon_id,data):
        clean=clean_settings(data)
        with self.factory.begin() as session:
            _lock_actor(session,token).require_salon_management(tenant_id,salon_id)
            salon=self._salon(session,tenant_id,salon_id,lock=True)
            if self._snapshot(session,salon)['version']!=data['version']:raise SettingsConflict()
            currency=clean.get('currency',salon.currency)
            if currency!=salon.currency:
                # Serialize against service writers and booking/move writers.
                list(session.scalars(select(Employee).where(Employee.salon_id==salon_id)
                    .order_by(Employee.id).with_for_update(of=Employee)))
                priced=session.scalar(select(Service.id).where(Service.salon_id==salon_id,
                    Service.archived_at.is_(None),Service.price.is_not(None)).limit(1))
                override=session.scalar(select(EmployeeService.employee_id).join(Service,Service.id==EmployeeService.service_id)
                    .where(EmployeeService.salon_id==salon_id,Service.salon_id==salon_id,
                        Service.archived_at.is_(None),EmployeeService.is_active.is_(True),
                        EmployeeService.custom_price.is_not(None)).limit(1))
                pending=session.scalar(select(Appointment.id).where(Appointment.tenant_id==tenant_id,
                    Appointment.salon_id==salon_id,Appointment.status=='confirmed',
                    Appointment.ends_at>func.clock_timestamp()).limit(1))
                if priced is not None or override is not None or pending is not None:
                    raise CurrencyConflict('Clear saved prices and resolve upcoming reservations first')
                salon.currency=currency
            salon.name,salon.city,salon.address=clean['name'],clean['city'],clean['address']
            settings=session.get(SalonReminderSettings,salon_id)
            if settings is None:
                settings=SalonReminderSettings(salon_id=salon_id);session.add(settings)
            settings.enabled,settings.lead_minutes=clean['enabled'],clean['lead_minutes']
            session.flush()
            return self._snapshot(session,salon)
