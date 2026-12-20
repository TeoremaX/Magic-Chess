"""Summarize actual live tests; distinguish command errors from safe negative rejection.
No raw audio, no model tuning and no upload. CSV from voice_ble_console.py.
"""
import argparse,csv,hashlib,json,statistics
from pathlib import Path
from dataset_store import LABELS,FILES,RANKS,NEGATIVES

NEG=set(NEGATIVES)

def rate(n,d):return n/d if d else None

def summarize(rows):
    if not rows:raise ValueError('CSV sin pruebas')
    n=len(rows)
    for r in rows:
        if r['expected'] not in LABELS or r['predicted'] not in LABELS:raise ValueError('Etiqueta no válida')
        if not 0<=float(r['confidence'])<=1:raise ValueError('Confianza fuera de rango')
    known=[r for r in rows if r['expected'] not in NEG]
    negatives=[r for r in rows if r['expected'] in NEG]
    accepted=[r for r in rows if r['predicted'] not in NEG]
    correct=[r for r in known if r['expected']==r['predicted']]
    wrong=[r for r in known if r['predicted'] not in NEG and r['expected']!=r['predicted']]
    rejected=[r for r in known if r['predicted'] in NEG]
    false=[r for r in negatives if r['predicted'] not in NEG]
    safe=[r for r in negatives if r['predicted'] in NEG]
    # The hybrid voice controller additionally enforces confidence >= .8.
    # Preserve the device-reported outcome; estimate the host confidence
    # gate separately (not full legality/turn/physical-board validation).
    host=[r for r in accepted if float(r['confidence'])>=.8]
    host_correct=sum(r['expected']==r['predicted'] for r in host)
    def per(group):
        out={}
        for label in group:
            g=[r for r in rows if r['expected']==label]
            if not g:continue
            k=sum(r['predicted']==label for r in g)
            out[label]={'n':len(g),'exact':k,'rejected':sum(r['predicted'] in NEG for r in g) if label not in NEG else 0,
                        'wrong_command':sum(r['predicted'] not in NEG and r['predicted']!=label for r in g),
                        'safe_negative':sum(r['predicted'] in NEG for r in g) if label in NEG else 0,
                        'rms_median':statistics.median(float(r['rms']) for r in g)}
        return out
    def subset(group):
        g=[r for r in known if r['expected'] in group]
        return {'n':len(g),'correct':sum(r['expected']==r['predicted'] for r in g)}
    return {'n':n,'exact':sum(r['expected']==r['predicted'] for r in rows),
            'command_n':len(known),'correct_commands':len(correct),'rejected_commands':len(rejected),
            'wrong_commands':len(wrong),'negative_n':len(negatives),'safe_negatives':len(safe),'false_triggers':len(false),
            'command_success':rate(len(correct),len(known)),
            'accepted_command_precision':rate(len(correct),len(accepted)),
            'false_trigger_rate':rate(len(false),len(negatives)),
            'host_confidence_gate':{'threshold':.8,'accepted':len(host),'correct':host_correct,
                        'precision':rate(host_correct,len(host)),'command_success':rate(host_correct,len(known))},
            'letters':subset(FILES),'numbers':subset(RANKS),'per_class':per(LABELS),
            'inference_ms_median':statistics.median(float(r['ms']) for r in rows),
            'modes':sorted(set(r.get('mode','unknown') or 'unknown' for r in rows))}

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('csv',type=Path);p.add_argument('--condition')
    p.add_argument('--model-id');p.add_argument('--participant');p.add_argument('--output',type=Path)
    a=p.parse_args();raw=a.csv.read_bytes()
    with a.csv.open(encoding='utf-8-sig',newline='') as f:rows=list(csv.DictReader(f))
    result=summarize(rows)
    def recorded(key,override,fallback):
        values=sorted({r[key] for r in rows if r.get(key)})
        return override or (values[0] if len(values)==1 else values if values else fallback)
    result.update(csv_name=a.csv.name,csv_sha256=hashlib.sha256(raw).hexdigest(),
                  condition=recorded('condition',a.condition,'no_documentada'),
                  model_id=recorded('model_id',a.model_id,'no_documentado'),
                  participant=recorded('participant',a.participant,'no_documentado'))
    print(json.dumps(result,ensure_ascii=False,indent=2))
    if a.output:
        a.output.parent.mkdir(parents=True,exist_ok=True)
        with a.output.open('x',encoding='utf-8') as f:json.dump(result,f,ensure_ascii=False,indent=2)
if __name__=='__main__':main()
