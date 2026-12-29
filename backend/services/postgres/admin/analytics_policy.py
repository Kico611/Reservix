"""Pure reporting rules: local appointment date, not creation/payment date."""
from datetime import date, timedelta
from collections import defaultdict
from decimal import Decimal

STATUSES=('confirmed','completed','cancelled','no_show')
SOURCES=('whatsapp','admin','import')

def report_range(today, period, first=None, last=None):
    if period=='week':
        first=today-timedelta(days=today.weekday());last=today
    elif period=='month':
        first=today.replace(day=1);last=today
    elif period=='last_month':
        last=today.replace(day=1)-timedelta(days=1);first=last.replace(day=1)
    elif period!='custom':
        raise ValueError('Invalid period')
    if not first or not last or not date(2000,1,1)<=first<=last<=date(2100,12,30) or (last-first).days>=366:
        raise ValueError('Invalid reporting range (maximum 366 days)')
    return first,last


def summarize(rows, first, last):
    counts=dict.fromkeys(STATUSES,0);sources=dict.fromkeys(SOURCES,0)
    values=defaultdict(Decimal);unpriced=0;booked_seconds=completed_seconds=0
    workers={};services={};series={}
    monthly=(last-first).days>=31
    day=first
    while day<=last:
        key=day.strftime('%Y-%m') if monthly else day.isoformat()
        series.setdefault(key,{'date':key,'total':0,'completed':0})
        day+=timedelta(days=1)
    for row in rows:
        # group tuple: date, employee id/name, service id/name, status, source,
        # currency, count, priced count, price sum, duration seconds.
        day,eid,en,sid,sn,status,source,currency,n,priced,amount,duration=row
        counts[status]+=n;sources[source]+=n
        key=day.strftime('%Y-%m') if monthly else day.isoformat()
        series[key]['total']+=n
        for group,ident,name in ((workers,eid,en),(services,sid,sn)):
            entry=group.setdefault(ident,{'id':str(ident),'name':name,'total':0,'completed':0,'cancelled':0,'no_show':0,'values':defaultdict(Decimal)})
            entry['total']+=n
            if status!='confirmed':entry[status]+=n
            if status=='completed' and priced:entry['values'][currency]+=Decimal(amount)
        if status in ('confirmed','completed'):booked_seconds+=duration or 0
        if status=='completed':
            completed_seconds+=duration or 0;series[key]['completed']+=n;unpriced+=n-priced
            if priced:values[currency]+=Decimal(amount)
    def money(mapping):return [{'currency':c,'amount':str(v.quantize(Decimal('0.01')))} for c,v in sorted(mapping.items())]
    def ranked(group):
        return [dict(x,values=money(x['values'])) for x in sorted(group.values(),key=lambda x:(-x['completed'],-x['total'],x['name'].casefold(),x['id']))]
    return {'counts':counts,'total':sum(counts.values()),'sources':sources,'completed_values':money(values),'unpriced_completed':unpriced,
        'booked_minutes':int(booked_seconds//60),'completed_minutes':int(completed_seconds//60),
        'series':list(series.values()),'series_unit':'month' if monthly else 'day','employees':ranked(workers),'services':ranked(services)}
