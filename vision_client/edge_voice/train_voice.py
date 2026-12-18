"""Train real recorded data; export a compact mixed-precision MLP for nRF52840.
No TensorFlow runtime required on the board. Weights int8, float biases/activations.
"""
import argparse,csv,json
from pathlib import Path
import numpy as np
from sklearn.neural_network import MLPClassifier
from sklearn.preprocessing import StandardScaler
from sklearn.metrics import accuracy_score,balanced_accuracy_score,classification_report,confusion_matrix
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

def export_header(path,labels,mean,inv,q,biases):
    s='#pragma once\n#include <stdint.h>\n// Generated from actual dataset. Do not edit.\n'
    s+=f'constexpr int VC_IN={INPUT}, VC_H1={q[0][0].shape[1]}, VC_H2={q[1][0].shape[1]}, VC_OUT={len(labels)};\n'
    s+='static const char* const VC_LABELS[VC_OUT] = {'+','.join(json.dumps(str(x)) for x in labels)+'};\n'
    s+=emit_array('VC_MEAN',mean,'float')+emit_array('VC_INV',inv,'float')
    for i,((w,scale),b) in enumerate(zip(q,biases),1):
        s+=emit_array(f'VC_W{i}',w,'int8_t')+emit_array(f'VC_B{i}',b,'float')+f'constexpr float VC_S{i}={float_literal(scale)};\n'
    path.parent.mkdir(parents=True,exist_ok=True);path.write_text(s,encoding='utf-8')

def load(root,labels,source=None):
    partition={s:[] for s in ('train','validation','test')};m=rows(root)
    if not m:raise SystemExit('Dataset vacio. Graba audios reales antes de entrenar.')
    for r in m:
        if r['label'] not in labels or (source and r.get('source')!=source):continue
        if SPEAKERS.get(r['speaker'])!=r['split']:raise ValueError('Reparto por participante incorrecto')
        path=(root/r['path']).resolve()
        if not path.is_relative_to(root.resolve()):raise ValueError('Ruta de audio no valida')
        pcm=np.frombuffer(validate_wav(path.read_bytes()),dtype='<i2')
        partition[r['split']].append((extract(pcm),r['label'],r['speaker'],r['source']))
    result={}
    for s,items in partition.items():
        seen={x[1] for x in items};missing=set(labels)-seen
        if missing:raise SystemExit(f'Faltan clases en {s}: '+', '.join(sorted(missing)))
        count={l:sum(x[1]==l for x in items) for l in labels}
        if s=='train' and min(count.values())<2:raise SystemExit('Minimo dos muestras de entrenamiento por clase (ideal: 40 o mas).')
        print(s,len(items),'audios',count,'| fuentes:',{src:sum(x[3]==src for x in items) for src in ('pc','nrf52840')},flush=True)
        result[s]=(np.stack([x[0] for x in items]),np.array([x[1] for x in items]))
    return result

def main():
    p=argparse.ArgumentParser();p.add_argument('--dataset',type=Path,default=DATA);p.add_argument('--pilot',action='store_true');p.add_argument('--source',choices=['pc','nrf52840'],help='Filtra por microfono');p.add_argument('--epochs',type=int,default=120);a=p.parse_args()
    labels=PILOT if a.pilot else LABELS
    data=load(a.dataset,labels,a.source);X,y=data['train'];sc=StandardScaler().fit(X)
    mean=sc.mean_.astype(np.float32);inv=(1/np.maximum(sc.scale_,1e-4)).astype(np.float32)
    model=MLPClassifier(hidden_layer_sizes=(64,32),activation='relu',solver='adam',alpha=.001,batch_size=min(64,len(X)),max_iter=a.epochs,random_state=42,verbose=True)
    model.fit(np.clip((X-mean)*inv,-5,5),y)
    q=quantize(model.coefs_);biases=[x.astype(np.float32) for x in model.intercepts_];classes=model.classes_
    out=HERE/'results';out.mkdir(exist_ok=True)
    report={'architecture':[INPUT,64,32,len(classes)],'mode':'pilot' if a.pilot else 'full','source':a.source or 'mixed','labels':classes.tolist(),'input':'PCM16 mono 16 kHz, 1.5 s, 48x24 log-mel','weight_bytes':sum(w.nbytes for w,_ in q),'partitions':{}}
    for split,(xs,ys) in data.items():
        prob=infer_q(xs,mean,inv,q,biases);pred=classes[prob.argmax(1)]
        correct=pred==ys;accepted=prob.max(1)>=.80
        result=dict(n=len(ys),accuracy=float(accuracy_score(ys,pred)),balanced_accuracy=float(balanced_accuracy_score(ys,pred)),coverage_at_080=float(accepted.mean()),accuracy_accepted_at_080=float(correct[accepted].mean()) if accepted.any() else None,per_class=classification_report(ys,pred,labels=classes,zero_division=0,output_dict=True))
        # Rejection calibration: use validation only to choose a threshold.
        if split=='validation':
            neg=np.isin(ys,['ruido','desconocido'])
            candidate=~np.isin(pred,['ruido','desconocido'])
            result['threshold_sweep']=[]
            for threshold in (.60,.70,.80,.85,.90,.95):
                acc=prob.max(1)>=threshold
                result['threshold_sweep'].append(dict(threshold=threshold,coverage=float(acc.mean()),accuracy_if_accepted=float(correct[acc].mean()) if acc.any() else None,false_trigger_on_negatives=float((acc[neg]&candidate[neg]).mean()) if neg.any() else None))
        report['partitions'][split]=result
        print(split,'accuracy quantized',result['accuracy'],'coverage',result['coverage_at_080'])
        cm=confusion_matrix(ys,pred,labels=classes)
        with (out/f'confusion_{split}.csv').open('w',newline='',encoding='utf-8') as f:
            w=csv.writer(f);w.writerow(['real / pred',*classes]);w.writerows([[l,*r] for l,r in zip(classes,cm)])
    (out/'model_report.json').write_text(json.dumps(report,indent=2),encoding='utf-8')
    arrays={'labels':classes,'mean':mean,'inv':inv}
    for i,((w,s),b) in enumerate(zip(q,biases),1):arrays.update({f'w{i}':w,f's{i}':s,f'b{i}':b})
    np.savez_compressed(out/'voice_model.npz',**arrays)
    header=HERE.parent/'firmware'/'voice_tinyml'/'voice_model.h';export_header(header,classes,mean,inv,q,biases)
    print('Modelo generado:',header,'| bytes de pesos:',report['weight_bytes'])
    print('Mira results/model_report.json y confusion_test.csv. Accuracy no garantiza reconocer secuencias completas.')
if __name__=='__main__':main()
