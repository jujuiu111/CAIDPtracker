"""Produce CAIDP v1 chart-ready CSVs from classified_mentions.csv.
Run: python3 summarize.py
"""
import csv
from collections import Counter
from pathlib import Path
P=Path(__file__).resolve().parent
ORGS=['CAIDP','EPIC','AI Now','Stanford HAI','FLI','Data & Society']
ROLES=['Expert source','Cited research','Advocate','Criticized','Other']
TYPES=['Mainstream','Tech trade','Policy','International','Unclassified']

def load(p):
    with p.open(newline='',encoding='utf-8-sig') as f:return list(csv.DictReader(f))
def save(name,head,rows):
    p=P/name
    with p.open('w',newline='',encoding='utf-8-sig') as f:
        w=csv.writer(f);w.writerow(head);w.writerows(rows)
    print('Created',p.name)

def main():
    src=P/'classified_mentions.csv'
    if not src.exists():raise SystemExit('Run python3 classify.py --all first.')
    allrows=load(src)
    eligible=[r for r in allrows if r.get('report_eligible')=='Yes']
    n=len(eligible)
    counts=Counter(r.get('organization') for r in eligible)
    share=[[o,counts[o],round(counts[o]/n*100,1) if n else 0] for o in ORGS]
    save('chart1_share_of_voice.csv',['Organization','Earned mentions (provisional)','Share of retrieved earned mentions (%)'],share)
    outlet=Counter((r.get('organization'),r.get('outlet_type') or 'Unclassified') for r in eligible)
    save('chart2_outlet_mix.csv',['Organization']+TYPES,[[o]+[outlet[(o,t)] for t in TYPES] for o in ORGS])
    roles=Counter((r.get('organization'),r.get('llm_role')) for r in eligible)
    quotes=Counter(r.get('organization') for r in eligible if r.get('llm_direct_quote')=='Yes')
    role_rows=[]
    for o in ORGS:
        role_rows.append([o]+[roles[(o,k)] for k in ROLES]+[quotes[o],counts[o],round(100*quotes[o]/counts[o],1) if counts[o] else 'N/A'])
    save('chart3_roles_quote_rate.csv',['Organization']+ROLES+['Direct quotes','Earned mentions','Quote rate (%)'],role_rows)
    verified=Counter(r.get('organization') for r in allrows if r.get('verification_status','').strip().lower()=='reviewed')
    statuses=Counter(r.get('llm_status','') for r in allrows)
    save('audit_summary.csv',['Metric','Value'],[
        ['Source rows',len(allrows)],['AI-classified rows',statuses['classified']],
        ['Unknown/unretrievable rows',len(allrows)-statuses['classified']],['Provisional earned-media rows in 30-day window',len(eligible)],
        ['Manually reviewed rows marked Reviewed',sum(verified.values())],
        ['Reporting window','Dates drawn from machine current UTC day minus 30 days'],
        ['Acquisition source','Google News RSS unless tracker.py explicitly re-enabled GDELT'],
        ['Warning','Provisional: complete independent hand review before claiming confirmed press visibility']])
    print('Eligible provisional earned rows:',n)
if __name__=='__main__':main()
