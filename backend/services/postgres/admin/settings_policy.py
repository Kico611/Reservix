"""Validate editable salon fields; immutable booking configuration is excluded."""
import re
from core.webhook_security import db_safe_text

def clean_settings(data):
    result={}
    for key,limit in [('name',150),('city',100),('address',255)]:
        value=data.get(key)
        if value is None and key=='address':value=''
        if not isinstance(value,str) or not db_safe_text(value):raise ValueError('Invalid text')
        value=' '.join(value.split())
        if len(value)>limit or (key!='address' and not value):raise ValueError('Invalid text length')
        result[key]=value or None
    enabled=data.get('reminder_enabled');lead=data.get('lead_minutes')
    if enabled not in ('yes','no') or not isinstance(lead,str) or not re.fullmatch(r'[0-9]{1,5}',lead) or not 60<=int(lead)<=10080:
        raise ValueError('Invalid reminder settings')
    result.update(enabled=enabled=='yes',lead_minutes=int(lead))
    if 'currency' in data:
        if data['currency'] not in ('BAM','EUR'): raise ValueError('Invalid currency')
        result['currency']=data['currency']
    return result
