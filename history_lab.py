"""Read-only diagnostics on history responses already obtained by the normal queue."""
from collections import Counter
import cf_trial
import float_rules as rules


def separated(n,items):
    windows=[]
    for score,row in items:
        f=row[1]
        width=rules.float_deal_window(n,f,scale=2)
        if not width or score[3]<=0 or any(abs(f-x)<=width+w for x,w,_ in windows):continue
        windows.append((f,width,score[3]*(1+score[0])))
        if len(windows)==3:break
    return sum(v for _,_,v in windows)


def estimate(n,row,history,patterns,now):
    f=row[1]
    if f is None:return
    w=rules.float_deal_window(n,f,scale=2)
    if not w:return
    near=rules.latest_float_copies(rules.plain_sale_rows(n,[r[:4] for r in history
          if now-14*86400<=r[0]<=now and r[2]!=None and abs(r[2]-f)<=w and
          (len(r)<5 or (r[4] or 0)<=.3*r[1]) and (round(r[2],8),r[3])!=(round(f,8),row[2])],patterns))
    if not any(t>=now-7*86400 and abs(x-f)<=w/2 for t,_,x,_ in near):return
    values=[(x,p) for _,p,x,_ in near]
    z=rules.estimate_float_price(values,f,w,3)
    if z:
        close=rules.estimate_float_price([(x,p) for x,p in values if abs(x-f)<=w/2],f,w,3)
        return z.price,z.conservative,close.price


def audit(order,attempted,active,shared,lots,patterns,before,data,now,deal):
    net=cf_trial.csfloat_net_factor(deal)
    matches={**active,**shared}
    current=[n for n in dict.fromkeys(order) if n in attempted][:20]
    def gain(n):return matches[n][0][0][3]
    ranked=sorted(active,key=lambda n:active[n][0][0],reverse=True)
    neg=[n for n in current if n in active and gain(n)<0]
    result=dict(status='ok' if lots and current else 'no_input',requests=len(current),
                cf_top=ranked[:20],negative_cf_top=[n for n in ranked[:20] if gain(n)<0],
                negative=neg,negative_ahead=[n for n in neg if any(gain(b)>0 for b in ranked[ranked.index(n)+1:])],
                shared=list(shared))
    # Compare only names with observed responses. Leave unrelated slots fixed.
    eligible=[n for n in order if n in matches and n in attempted]
    def variant(key):
        new=iter(sorted(eligible,key=key,reverse=True))
        return [next(new) if n in matches else n for n in current]
    variants=dict(current=current,dual=variant(lambda n:matches[n][0][0]),
                  multi=variant(lambda n:separated(n,matches[n])))
    stats=Counter()
    unstable=[]
    gained={}
    for n in attempted & lots.keys():
        if data['fetched'].get(n,0)<now:continue
        done=set()
        for row in lots[n]:
            if not row[4] or row[4] in done or row[1] is None or not rules.plain_sale_rows(n,[(0,row[0],row[1],row[2])],patterns):continue
            done.add(row[4])
            a=estimate(n,row,before.get(n,()),patterns,now)
            b=estimate(n,row,data['sales'].get(n,()),patterns,now)
            if not a:
                if b:gained[n]=gained.get(n,0)+1
                continue
            stats['priced']+=1
            stats['outer_drop10']+=a[0]<.9*a[2]
            if a[0]*net>row[0]>=a[1]*net:
                stats['unstable']+=1
                if len(unstable)<40:
                    unstable.append(dict(name=n,lid=str(row[4]),buy=row[0],before=a,after=b))
                if b:
                    stats['resolved_positive']+=b[1]*net>row[0]
                    stats['resolved_negative']+=b[0]*net<=row[0]
    result['estimates']=dict(stats)
    result['unstable_examples']=unstable
    for k,names in variants.items():
        count=sum(gained.get(n,0) for n in names)
        result[k]=dict(gained=count,per100=100*count/len(names) if names and lots else None,
                       moved=sum(x!=y for x,y in zip(names,current)))
    return result
