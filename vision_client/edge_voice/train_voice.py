"""Train real recorded data; export a compact mixed-precision MLP for nRF52840.
No TensorFlow runtime required on the board. Weights int8, float biases/activations.
"""
import argparse,csv,json,hashlib,re
from collections import Counter,defaultdict
from pathlib import Path
import numpy as np
from sklearn.neural_network import MLPClassifier
from sklearn.preprocessing import StandardScaler
from sklearn.metrics import accuracy_score,balanced_accuracy_score,classification_report,confusion_matrix,log_loss
from dataset_store import DATA,LABELS,PILOT,SPEAKERS,rows,validate_wav,target
from features import extract,INPUT

HERE=Path(__file__).resolve().parent

def quantize(weights):
    result=[]
    for w in weights:
        scale=max(float(np.max(np.abs(w)))/127,1e-8)
        result.append((np.clip(np.rint(w/scale),-127,127).astype(np.int8),scale))
    return result

def infer_q(X,mean,inv,weights,biases):
    a=np.clip((X-mean)*inv,-5,5)
    for i,((w,scale),b) in enumerate(zip(weights,biases)):
        a=a@(w.astype(np.float32)*scale)+b
        if i<len(weights)-1:a=np.maximum(a,0)
    a=np.exp(a-a.max(axis=1,keepdims=True))
    return a/a.sum(axis=1,keepdims=True)

def float_literal(x):
    s=format(float(x),'.9g')
    if '.' not in s and 'e' not in s:s+='.0'
    return s+'f'

def emit_array(name,a,kind):
    flat=np.asarray(a).reshape(-1)
    fn=str if kind=='int8_t' else float_literal
    values=[fn(int(v) if kind=='int8_t' else v) for v in flat]
    lines=['  '+','.join(values[i:i+16]) for i in range(0,len(values),16)]
    return f'static const {kind} {name}[{len(values)}] = {{\n'+',\n'.join(lines)+'\n};\n'

def export_header(path,labels,mean,inv,q,biases,threshold=.80,pdm_gain=13):
    s='#pragma once\n#include <stdint.h>\n// Generated from actual dataset. Do not edit.\n'
    s+=f'#define VC_PDM_GAIN {pdm_gain}\n'
    s+=f'constexpr int VC_IN={INPUT}, VC_H1={q[0][0].shape[1]}, VC_H2={q[1][0].shape[1]}, VC_OUT={len(labels)};\n'
    s+=f'constexpr float VC_MIN_CONFIDENCE={float_literal(threshold)};\n'
    s+='static const char* const VC_LABELS[VC_OUT] = {'+','.join(json.dumps(str(x)) for x in labels)+'};\n'
    s+=emit_array('VC_MEAN',mean,'float')+emit_array('VC_INV',inv,'float')
    for i,((w,scale),b) in enumerate(zip(q,biases),1):
        s+=emit_array(f'VC_W{i}',w,'int8_t')+emit_array(f'VC_B{i}',b,'float')+f'constexpr float VC_S{i}={float_literal(scale)};\n'
    path.parent.mkdir(parents=True,exist_ok=True);path.write_text(s,encoding='utf-8')

def load(root,labels,source=None,eval_source=None):
    """Keep original speaker partitions; mixed training by default, Sense evaluation."""
    partition={s:[] for s in ('train','validation','test')};m=rows(root)
    if not m:raise SystemExit('Dataset vacio. Importa los datos anteriores o graba audios.')
    seen={}
    for r in m:
        src=r.get('source') or 'pc';split=r['split']
        wanted=source if split=='train' else eval_source
        if r['label'] not in labels or (wanted not in (None,'mixed') and src!=wanted):continue
        if SPEAKERS.get(r['speaker'])!=split:raise ValueError('Reparto por participante incorrecto')
        path=(root/r['path']).resolve()
        if not path.is_relative_to(root.resolve()):raise ValueError('Ruta de audio no valida')
        data=validate_wav(path.read_bytes());digest=hashlib.sha256(data).digest()
        key=(split,r['speaker'],r['label'])
        if digest in seen:
            if seen[digest]!=key:raise ValueError('Audio identico con etiquetas/participantes distintos: '+r['path'])
            continue # duplicate copies are not extra evidence
        seen[digest]=key
        pcm=np.frombuffer(data,dtype='<i2').copy()
        partition[split].append((pcm,r['label'],r['speaker'],src))
    for split,items in partition.items():
        count=Counter(x[1] for x in items);missing=set(labels)-set(count)
        if missing:raise SystemExit(f'Faltan clases en {split} (fuente {source if split=="train" else eval_source}): '+', '.join(sorted(missing)))
        if split=='train' and min(count.values())<2:raise SystemExit('Minimo dos muestras reales por clase de entrenamiento.')
        print(split,len(items),'audios reales',dict(count),'| fuentes:',dict(Counter(x[3] for x in items)),flush=True)
        if len(set(x[2] for x in items))<2 and split=='train':print('AVISO: un solo hablante de entrenamiento; generalizacion limitada.')
    return partition

def augment(pcm,rng,noise_pool):
    """Small label-preserving changes. Never transform validation or test."""
    x=pcm.astype(np.float32)/32768
    n=len(x);t=np.arange(n,dtype=np.float32);speed=rng.uniform(.91,1.09)
    offset=rng.integers(-1300,1301)
    x=np.interp((t-n/2)*speed+n/2-offset,t,x,left=0,right=0)
    x*=10**(rng.uniform(-5,5)/20)
    if noise_pool and rng.random()<.75:
        noise=noise_pool[int(rng.integers(len(noise_pool)))].astype(np.float32)/32768
        noise=np.roll(noise,int(rng.integers(n)));noise-=noise.mean()
        scale=np.sqrt(np.mean(x*x)+1e-8)/max(np.sqrt(np.mean(noise*noise)),1e-5)
        x+=noise*min(scale,2)*10**(-rng.uniform(14,30)/20)
    else:x+=rng.normal(0,rng.uniform(.0002,.0015),n)
    return np.clip(np.round(x*32768),-32768,32767).astype(np.int16)

def training_features(items,labels,aug_count,seed=42):
    rng=np.random.default_rng(seed);group=defaultdict(list)
    for x,label,_,_ in items:group[label].append(x)
    X=[];y=[];noise_pool=group.get('ruido',[])
    desired=int(np.median([len(group[l]) for l in labels]))*(aug_count+1)
    for l in labels:
        examples=group[l]
        for x in examples:X.append(extract(x));y.append(l)
        # Balance small classes without removing any original WAV.
        extra=min(max(0,desired-len(examples)),len(examples)*max(aug_count*2,0))
        for i in range(extra):
            X.append(extract(augment(examples[i%len(examples)],rng,noise_pool)));y.append(l)
    order=rng.permutation(len(y));return np.stack(X)[order],np.array(y)[order]

def plain_features(items):return np.stack([extract(a[0]) for a in items]),np.array([a[1] for a in items])
def fit_candidates(X,y,val_x,val_y,mean,inv,epochs):
    best=None;trials=[]
    classes=np.unique(y);xn=np.clip((X-mean)*inv,-5,5)
    for hidden,alpha in [((32,16),.006),((48,24),.012)]:
        model=MLPClassifier(hidden_layer_sizes=hidden,activation='relu',solver='adam',alpha=alpha,
                            batch_size=min(64,len(X)),random_state=42,learning_rate_init=.001)
        local=None;stale=0
        for epoch in range(1,epochs+1):
            model.partial_fit(xn,y,classes=classes)
            q=quantize(model.coefs_);biases=[b.astype(np.float32).copy() for b in model.intercepts_]
            prob=infer_q(val_x,mean,inv,q,biases)
            ba=float(balanced_accuracy_score(val_y,classes[prob.argmax(1)]))
            loss=float(log_loss(val_y,prob,labels=classes))
            mod=(ba,-loss)
            if local is None or mod>local['score']:
                local=dict(score=mod,epoch=epoch,architecture=list(hidden),weights=q,biases=biases,alpha=alpha);stale=0
            else:stale+=1
            if epoch>=20 and stale>=15:break
        print('Validacion',hidden,'mejor epoch',local['epoch'],'balanced accuracy',round(local['score'][0],3),flush=True)
        trials.append(dict(architecture=list(hidden),alpha=alpha,epoch=local['epoch'],balanced_accuracy=local['score'][0],log_loss=-local['score'][1]))
        if best is None or local['score']>best['score']:best=local
    return best,trials

def threshold_sweep(prob,ys,classes):
    pred=classes[prob.argmax(1)];conf=prob.max(1);neg=np.isin(ys,['ruido','desconocido'])
    candidate=~np.isin(pred,['ruido','desconocido']);sweep=[]
    for threshold in (.80,.85,.90,.95):
        accepted=(conf>=threshold)&candidate
        known=~neg;correct=pred==ys
        sweep.append(dict(threshold=threshold,coverage=float(accepted[known].mean()) if known.any() else 0,
            accuracy_if_accepted=float(correct[accepted].mean()) if accepted.any() else None,
            false_trigger_on_negatives=float(accepted[neg].mean()) if neg.any() else None))
    eligible=[r for r in sweep if r['false_trigger_on_negatives']==0 and (r['accuracy_if_accepted'] or 0)>=.85 and r['coverage']>0]
    return (max(eligible,key=lambda r:(r['coverage'],r['threshold']))['threshold'] if eligible else .95),sweep,bool(eligible)

def recorder_gain(path):
    # Inspect the user's local recorder sketch: it may have a calibrated gain
    # different from the repository default. No firmware or audio is changed.
    values={int(v) for v in re.findall(r'PDM\s*\.\s*setGain\s*\(\s*(\d+)\s*\)',path.read_text(encoding='utf-8'))}
    if len(values)!=1 or not 0<=next(iter(values))<=80:
        raise ValueError('Ganancia del grabador no identificable. Indica --pdm-gain con el valor que utilizaste.')
    return next(iter(values))

def participant_stats(items,labels):
    return {p:{'total':sum(x[2]==p for x in items),
               'sources':dict(Counter(x[3] for x in items if x[2]==p)),
               'classes':{l:sum(x[2]==p and x[1]==l for x in items) for l in labels}}
            for p in sorted({x[2] for x in items})}

def main():
    p=argparse.ArgumentParser();p.add_argument('--dataset',type=Path,default=DATA);p.add_argument('--pilot',action='store_true')
    p.add_argument('--source',choices=['pc','nrf52840','mixed'],default='mixed',help='Fuente de entrenamiento, incluye PC por defecto')
    p.add_argument('--eval-source',choices=['pc','nrf52840','mixed'],help='Fuente de validacion/test (por defecto Sense, o la fuente unica)')
    p.add_argument('--epochs',type=int,default=100);p.add_argument('--augment',type=int,default=4)
    p.add_argument('--pdm-gain',type=int,help='Ganancia de inferencia 0..80; por defecto lee el firmware local del grabador')
    a=p.parse_args()
    if not 1<=a.epochs<=300 or not 0<=a.augment<=12:p.error('epochs 1..300, augment 0..12')
    try:
        gain=a.pdm_gain if a.pdm_gain is not None else recorder_gain(HERE.parent/'firmware'/'voice_pdm_test'/'voice_pdm_test.ino')
        if not 0<=gain<=80:raise ValueError('Ganancia PDM fuera de rango (0..80)')
    except (OSError,ValueError) as exc:p.error(str(exc))
    print('Ganancia PDM para el modelo:',gain,'| no modifica los WAV anteriores',flush=True)
    labels=PILOT if a.pilot else LABELS
    eval_source=a.eval_source or ('nrf52840' if a.source=='mixed' else a.source)
    data=load(a.dataset,labels,a.source,eval_source)
    X,y=training_features(data['train'],labels,a.augment)
    print('Entrenamiento:',len(data['train']),'WAV reales ->',len(y),'ejemplos con aumentos',flush=True)
    sc=StandardScaler().fit(X);mean=sc.mean_.astype(np.float32);inv=(1/np.maximum(sc.scale_,1e-4)).astype(np.float32)
    vx,vy=plain_features(data['validation']);classes=np.unique(y)
    best,trials=fit_candidates(X,y,vx,vy,mean,inv,a.epochs);q=best['weights'];biases=best['biases']
    threshold,sweep,calibrated=threshold_sweep(infer_q(vx,mean,inv,q,biases),vy,classes)
    out=HERE/'results';out.mkdir(exist_ok=True)
    report={'architecture':[INPUT,*best['architecture'],len(classes)],'mode':'pilot' if a.pilot else 'full',
        'source':a.source,'eval_source':eval_source,'labels':classes.tolist(),'input':'PCM16 mono 16 kHz, 1.5 s, 48x24 log-mel pooled to 16x24',
        'pdm_gain':gain,'weight_bytes':sum(w.nbytes for w,_ in q),'threshold':threshold,'validation_target_met':calibrated,
        'validation_sweep':sweep,'trials':trials,'augmented_train_examples':len(y),'partitions':{}}
    for split,items in data.items():
        xs,ys=plain_features(items);prob=infer_q(xs,mean,inv,q,biases);pred=classes[prob.argmax(1)]
        correct=pred==ys;neg=np.isin(ys,['ruido','desconocido']);accepted=(prob.max(1)>=threshold)&~np.isin(pred,['ruido','desconocido'])
        result=dict(n=len(ys),sources=dict(Counter(x[3] for x in items)),speakers=sorted(set(x[2] for x in items)),
            accuracy=float(accuracy_score(ys,pred)),balanced_accuracy=float(balanced_accuracy_score(ys,pred)),
            command_coverage=float(accepted[~neg].mean()) if (~neg).any() else 0,
            accuracy_accepted=float(correct[accepted].mean()) if accepted.any() else None,
            false_trigger_on_negatives=float(accepted[neg].mean()) if neg.any() else None,
            per_class=classification_report(ys,pred,labels=classes,zero_division=0,output_dict=True))
        result['by_speaker']=participant_stats(items,classes.tolist())
        report['partitions'][split]=result
        print(split,'accuracy real cuantizada',round(result['accuracy'],3),'cobertura comandos',round(result['command_coverage'],3))
        cm=confusion_matrix(ys,pred,labels=classes)
        with (out/f'confusion_{split}.csv').open('w',newline='',encoding='utf-8') as f:
            w=csv.writer(f);w.writerow(['real / pred',*classes]);w.writerows([[l,*r] for l,r in zip(classes,cm)])
    audit_report=a.dataset/'audit_report.json'
    if audit_report.is_file():
        report['dataset_audit']=json.loads(audit_report.read_text(encoding='utf-8'))
    (out/'model_report.json').write_text(json.dumps(report,indent=2),encoding='utf-8')
    arrays={'labels':classes,'mean':mean,'inv':inv,'threshold':np.float32(threshold)}
    for i,((w,s),b) in enumerate(zip(q,biases),1):arrays.update({f'w{i}':w,f's{i}':s,f'b{i}':b})
    np.savez_compressed(out/'voice_model.npz',**arrays)
    header=HERE.parent/'firmware'/'voice_tinyml'/'voice_model.h';export_header(header,classes,mean,inv,q,biases,threshold,gain)
    print('Modelo generado:',header,'| bytes de pesos:',report['weight_bytes'],'| umbral:',threshold)
    if not calibrated:print('AVISO: validacion no alcanza objetivo de rechazo; se requiere mas dato real y repetir.')
    if eval_source!='nrf52840':print('AVISO: evaluacion preliminar, no demuestra rendimiento en Sense.')
    print('Revisa results/model_report.json y confusion_test.csv; no ajustes hiperparametros usando test.')
if __name__=='__main__':main()
