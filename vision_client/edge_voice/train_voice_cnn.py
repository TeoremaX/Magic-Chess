"""Train a temporal CNN on all valid training WAVs; preserve v1 and original dataset.
Only real, held-out Sense audio is used for model selection and final evaluation.
"""
import argparse, csv, hashlib, json, wave
from datetime import datetime
from pathlib import Path
from collections import Counter, defaultdict
import numpy as np
from threadpoolctl import threadpool_limits
from sklearn.metrics import balanced_accuracy_score, accuracy_score, classification_report, confusion_matrix, log_loss
from dataset_store import DATA, LABELS, FILES, RANKS, SAMPLES, RATE
from train_voice import load, recorder_gain, participant_stats, emit_array, float_literal
from features_v2 import extract, STEPS, MELS
from temporal_cnn import fit, restore, predict
from voice_noise import mix, pools, choose, stress_items

HERE=Path(__file__).resolve().parent
CLASSES=np.array(LABELS)
NEG=('ruido','desconocido')

def augment(pcm,rng,noise_pool):
    x=pcm.astype(np.float32)/32768
    t=np.arange(len(x),dtype=np.float32)
    speed=rng.uniform(.85,1.15);offset=rng.integers(-1800,1801)
    x=np.interp((t-len(x)/2)*speed+len(x)/2-offset,t,x,left=0,right=0)
    # Random microphone spectral tilt (not a change of label).
    prev=np.r_[0.,x[:-1]]
    alpha=rng.uniform(-.45,.65);x=x-alpha*prev
    x*=10**(rng.uniform(-8,8)/20)
    if rng.random()<.8:
        if noise_pool and rng.random()<.7:
            noise=np.roll(noise_pool[int(rng.integers(len(noise_pool)))].astype(np.float32)/32768,int(rng.integers(len(x))))
            noise-=noise.mean()
        else:noise=rng.normal(0,1,len(x))
        rms=max(float(np.sqrt(np.mean(x*x))),.0002)
        noise*=rms/max(float(np.sqrt(np.mean(noise*noise))),1e-6)*10**(-rng.uniform(12,32)/20)
        x+=noise
    peak=max(1.,np.max(np.abs(x)))
    return np.clip(np.round(x/peak*32768),-32768,32767).astype(np.int16)

def read_synthetic(folder):
    """Separate optional SAPI WAV directory; never add them to real manifest."""
    out=[];seen=set()
    for label in LABELS:
        for path in sorted((folder/label).glob('*.wav')):
            try:
                with wave.open(str(path),'rb') as w:
                    if w.getsampwidth()!=2 or w.getnchannels()!=1:raise ValueError('PCM16 mono requerido')
                    rate=w.getframerate()
                    x=np.frombuffer(w.readframes(w.getnframes()),dtype='<i2').astype(np.float32)
                if not len(x) or not rate:raise ValueError('Audio vacio')
                if rate!=RATE:x=np.interp(np.arange(round(len(x)*RATE/rate))*rate/RATE,np.arange(len(x)),x)
                peak=np.max(np.abs(x));activity=np.flatnonzero(np.abs(x)>max(peak*.015,8))
                if not len(activity):raise ValueError('Sin voz')
                x=x[max(0,activity[0]-400):min(len(x),activity[-1]+401)]
                if len(x)>SAMPLES:raise ValueError('Palabra demasiado larga')
                pad=(SAMPLES-len(x))//2
                pcm=np.pad(np.clip(np.round(x),-32768,32767).astype(np.int16),(pad,SAMPLES-len(x)-pad))
                digest=hashlib.sha256(pcm.tobytes()).digest()
                if digest in seen:continue
                seen.add(digest);out.append((pcm,label))
            except (OSError,wave.Error,ValueError) as e:print('TTS omitido',path.name,e,flush=True)
    return out

def plain(items):
    return np.stack([extract(a[0]) for a in items]),np.array([LABELS.index(a[1]) for a in items])

def make_training(items,aug_count,synthetic,seed=42,robust=False):
    rng=np.random.default_rng(seed)
    noise=[a[0] for a in items if a[1]=='ruido']; backgrounds=pools(items)
    X=[];y=[];src=[]
    for pcm,label,speaker,source in items:
        X.append(extract(pcm));y.append(LABELS.index(label));src.append(source)
        for i in range(aug_count):
            sample=augment(pcm,rng,noise)
            if robust and label not in NEG and i%3!=0:
                bg=choose(backgrounds,rng)
                if bg is not None:sample=mix(sample,bg,rng,rng.uniform(8,20))
            X.append(extract(sample));y.append(LABELS.index(label));src.append(source)
    for pcm,label in synthetic:
        for x in (pcm,augment(pcm,rng,noise)):
            X.append(extract(x));y.append(LABELS.index(label));src.append('tts')
    X=np.stack(X);y=np.array(y);src=np.array(src)
    # Same weight per class, with greater weight for the actual deployment mic.
    # All real originals are included, even above collection plan quotas.
    weights=np.where(src=='nrf52840',2.,1.).astype(np.float32)
    for label in range(len(LABELS)):
        real=(y==label)&(src!='tts');tts=(y==label)&(src=='tts')
        weights[real]/=weights[real].sum()
        if tts.any():weights[tts]=.15/tts.sum()
    return X,y,weights,src

def norm(x,mean,inv):return np.clip((x-mean)*inv,-5,5).astype(np.float32)

def sweep(prob,y,min_threshold=.35):
    pred=prob.argmax(1);conf=prob.max(1);neg=np.isin(CLASSES[y],NEG);known=~neg
    possible=~np.isin(CLASSES[pred],NEG);correct=pred==y
    options=[]
    for t in np.arange(.35,1.,.05):
        t=float(round(t,2))
        if t<min_threshold:continue
        a=(conf>=np.float32(t))&possible
        options.append(dict(threshold=t,coverage=float(a[known].mean()),correct_command_rate=float((a&correct)[known].mean()),
            accuracy_accepted=float(correct[a].mean()) if a.any() else None,
            false_trigger_on_negatives=float(a[neg].mean()),accepted=int(a.sum())))
    good=[r for r in options if r['false_trigger_on_negatives']==0 and (r['accuracy_accepted'] or 0)>=.90 and r['coverage']>=.20]
    # If targets are unmet, keep a clearly marked experimental operating
    # point only when at least 80% of accepted validation commands are correct
    # and no validation negatives activate. Otherwise reject conservatively.
    fallback=[r for r in options if r['false_trigger_on_negatives']==0 and (r['accuracy_accepted'] or 0)>=.80 and r['accepted']>0]
    best=max(good or fallback,key=lambda r:(r['correct_command_rate'],r['threshold'])) if good or fallback else next(r for r in options if r['threshold']==.95)
    return best['threshold'],options,bool(good),best

def paired_sweep(clean,noisy,y):
    # Match the hybrid voice server's confidence floor (0.8).
    _,c,_,_=sweep(clean,y,.8);_,n,_,_=sweep(noisy,y,.8)
    pairs=[]
    for x,z in zip(c,n):
        ok=all(r['false_trigger_on_negatives']==0 and (r['accuracy_accepted'] or 0)>=.90 and r['coverage']>=.20 for r in (x,z))
        safe=all(r['false_trigger_on_negatives']==0 and (r['accuracy_accepted'] or 0)>=.80 and r['accepted']>0 for r in (x,z))
        # Prefer achieving goals in both conditions; then conservative
        # rejection of negatives before command success. No test score used.
        rank=(int(ok),int(safe),-max(x['false_trigger_on_negatives'],z['false_trigger_on_negatives']),
              min(x['accuracy_accepted'] or 0,z['accuracy_accepted'] or 0) if not safe else min(x['correct_command_rate'],z['correct_command_rate']),
              min(x['correct_command_rate'],z['correct_command_rate']),x['threshold'])
        pairs.append(dict(threshold=x['threshold'],clean=x,noisy=z,ok=ok,rank=rank))
    best=max(pairs,key=lambda r:r['rank'])
    return best,pairs

def export_header(path,shape,mean,inv,q,b,threshold,gain):
    c1,c2,h=shape
    s='#pragma once\n#include <stdint.h>\n// Generated temporal CNN, mixed precision. Do not edit.\n'
    s+=f'#define VC_MODEL_VERSION 2\n#define VC_PDM_GAIN {gain}\n'
    s+=f'constexpr int VC_STEPS={STEPS},VC_MELS={MELS},VC_C1={c1},VC_C2={c2},VC_H={h},VC_OUT={len(LABELS)};\n'
    s+=f'constexpr float VC_MIN_CONFIDENCE={float_literal(threshold)};\n'
    s+='static const char* const VC_LABELS[VC_OUT] = {'+','.join(json.dumps(x) for x in LABELS)+'};\n'
    s+=emit_array('VC_MEAN',mean,'float')+emit_array('VC_INV',inv,'float')
    for i,((w,scale),bias) in enumerate(zip(q,b),1):
        s+=emit_array(f'VC_W{i}',w,'int8_t')+emit_array(f'VC_B{i}',bias,'float')+f'constexpr float VC_S{i}={float_literal(scale)};\n'
    path.write_text(s,encoding='utf-8')

def metrics(prob,y,threshold):
    pred=prob.argmax(1);correct=pred==y
    neg=np.isin(CLASSES[y],NEG);a=(prob.max(1)>=np.float32(threshold))&~np.isin(CLASSES[pred],NEG)
    result=dict(n=len(y),accuracy=float(correct.mean()),balanced_accuracy=float(balanced_accuracy_score(y,pred)),
        command_coverage=float(a[~neg].mean()),correct_command_rate=float((a&correct)[~neg].mean()),
        accuracy_accepted=float(correct[a].mean()) if a.any() else None,
        false_trigger_on_negatives=float(a[neg].mean()),accepted=int(a.sum()),
        per_class=classification_report(y,pred,labels=np.arange(len(LABELS)),target_names=LABELS,zero_division=0,output_dict=True))
    for label in LABELS:
        ix=y==LABELS.index(label)
        result['per_class'][label].update(accepted=int(a[ix].sum()),correct_accepted=int((a&correct)[ix].sum()))
    for name,group in [('letters',FILES),('numbers',RANKS)]:
        ix=np.isin(CLASSES[y],group)
        result[name]=dict(n=int(ix.sum()),accuracy=float(correct[ix].mean()),correct_command_rate=float((a&correct)[ix].mean()))
    return result

def main():
    p=argparse.ArgumentParser()
    p.add_argument('--dataset',type=Path,default=DATA)
    p.add_argument('--epochs',type=int,default=60);p.add_argument('--augment',type=int,default=3)
    p.add_argument('--pdm-gain',type=int);p.add_argument('--synthetic',type=Path,help='Optional separate Windows TTS directory')
    p.add_argument('--output',type=Path)
    p.add_argument('--robust',action='store_true',help='Compare baseline and noise/chatter training; independent held-out noise stress tests')
    p.add_argument('--quick',action='store_true',help='Only first architecture (smoke test)')
    a=p.parse_args()
    if a.robust and a.augment<2:p.error('--robust necesita al menos dos aumentos')
    if not 1<=a.epochs<=150 or not 0<=a.augment<=8:p.error('epochs 1..150, augment 0..8')
    gain=a.pdm_gain if a.pdm_gain is not None else recorder_gain(HERE.parent/'firmware'/'voice_pdm_test'/'voice_pdm_test.ino')
    if not 0<=gain<=80:p.error('PDM gain 0..80')
    out=a.output or HERE/'results'/('cnn_v2_'+datetime.now().strftime('%Y%m%d_%H%M%S_%f'))
    if out.exists():p.error('Elige una carpeta nueva; no se sobreescriben resultados anteriores.')
    with threadpool_limits(limits=2,user_api='blas'):
        data=load(a.dataset,LABELS,'mixed','nrf52840')
        synth=read_synthetic(a.synthetic) if a.synthetic else []
        if a.synthetic and not synth:print('AVISO: no se encontro TTS util; se entrena solo con audios reales.')
        print('TTS separado:',len(synth),'WAV | fuentes reales y participantes intactos',flush=True)
        vx,vy=plain(data['validation']);tx,ty=plain(data['train'])
        # Fit normalization on real training data only, no validation/test.
        mean=tx.mean((0,1)).astype(np.float32);inv=(1/np.maximum(tx.std((0,1)),.03)).astype(np.float32)
        vx=norm(vx,mean,inv)
        trials=[];best=None
        shapes=[(16,24,32)] if a.quick else [(16,24,32),(24,32,48)]
        if a.robust:
            nvx,nvy=plain(stress_items(data['validation'],seed=701,snr_db=12))
            nvx=norm(nvx,mean,inv)
            # All candidates use the same held-out stress set for epoch selection.
            fvx=np.concatenate([vx,nvx]);fvy=np.concatenate([vy,nvy])
        else:fvx,fvy=vx,vy
        for robust in ([False,True] if a.robust else [False]):
            X,y,weights,src=make_training(data['train'],a.augment,synth,robust=robust)
            X=norm(X,mean,inv)
            print('Reales train:',len(ty),'| ejemplos train incluidos aumentos:',len(y),'| TTS (incl. aumentos):',sum(src=='tts'),'| ruido robusto:',robust,flush=True)
            modes=[('real',src!='tts')]
            if synth:modes.append(('real+tts',np.ones(len(src),dtype=bool)))
            for mode,mask in modes:
                for shape in (shapes if mode=='real' and not robust else shapes[:1]):
                    m=fit(X[mask],y[mask],weights[mask],fvx,fvy,shape,a.epochs,42)
                    model=restore(m['q'],m['b'])
                    prob=predict(vx,model)
                    if a.robust:
                        chosen,options=paired_sweep(prob,predict(nvx,model),vy)
                        threshold,ok=chosen['threshold'],chosen['ok']
                        score=(*chosen['rank'],*m['score'])
                    else:
                        threshold,options,ok,chosen=sweep(prob,vy)
                        score=(int(ok),chosen['correct_command_rate'] if ok else m['score'][0],*m['score'])
                    record=dict(mode=mode,noise_profile='robust' if robust else 'baseline',shape=shape,epoch=m['epoch'],balanced_accuracy=m['score'][0],threshold=threshold,
                                validation_target_met=ok,selected_operating_point=chosen,examples=int(mask.sum()))
                    trials.append(record);print('Candidato:',record,flush=True)
                    m.update(mode=mode,noise_profile=record['noise_profile'],threshold=threshold,options=options,ok=ok,rank=score)
                    if best is None or score>best['rank']:best=m
        # Test is read for features and scored only now, after fixed selection.
        q,b,shape,threshold=best['q'],best['b'],best['shape'],best['threshold'];model=restore(q,b)
        out.mkdir(parents=True,exist_ok=False)
        report=dict(version=2,architecture=['logmel_aligned_32x24',f'Conv1D5:{shape[0]}','avgpool2',f'Conv1D3:{shape[1]}','avgpool2',f'Dense:{shape[2]}','Dense:20'],
            labels=LABELS,dataset=str(a.dataset.resolve()),manifest_sha256=hashlib.sha256((a.dataset/'manifest.csv').read_bytes()).hexdigest(),
            pdm_gain=gain,weight_bytes=sum(w.nbytes for w,_ in q),threshold=threshold,source='mixed',eval_source='nrf52840',
            validation_target_met=best['ok'],mode=best['mode'],noise_profile=best['noise_profile'],robust_comparison=a.robust,trials=trials,validation_sweep=best['options'],
            synthetic_wavs=dict(Counter(l for _,l in synth)),augmentation_per_real=a.augment,
            all_real_training_wavs=len(ty),partitions={})
        for split,items in data.items():
            sx,sy=plain(items);prob=predict(norm(sx,mean,inv),model);m=metrics(prob,sy,threshold)
            m.update(sources=dict(Counter(x[3] for x in items)),by_speaker=participant_stats(items,LABELS))
            report['partitions'][split]=m
            cm=confusion_matrix(sy,prob.argmax(1),labels=np.arange(len(LABELS)))
            with (out/f'confusion_{split}.csv').open('w',newline='',encoding='utf-8') as f:
                w=csv.writer(f);w.writerow(['real / pred',*LABELS]);w.writerows([[l,*r] for l,r in zip(LABELS,cm)])
            print(split,'N',m['n'],'accuracy',round(m['accuracy'],3),'cobertura',round(m['command_coverage'],3),
                'correctos de todos los comandos',round(m['correct_command_rate'],3),'numeros',round(m['numbers']['accuracy'],3),flush=True)
        if a.robust:
            report['stress_conditions']={'snr_db':12,'mixed_labels':'18 command classes','negative_examples':'unchanged',
                 'noise_sources':'ruido/desconocido exclusively from same held-out split','partitions':{}}
            for split,seed in [('validation',701),('test',702)]:
                sx,sy=plain(stress_items(data[split],seed=seed,snr_db=12))
                m=metrics(predict(norm(sx,mean,inv),model),sy,threshold)
                report['stress_conditions']['partitions'][split]=m
                print('Stress',split,'correctos',round(m['correct_command_rate'],3),'precision aceptadas',m['accuracy_accepted'],flush=True)
        audit=a.dataset/'audit_report.json'
        if audit.is_file():report['dataset_audit']=json.loads(audit.read_text(encoding='utf-8'))
        (out/'model_report.json').write_text(json.dumps(report,indent=2),encoding='utf-8')
        export_header(out/'voice_model.h',shape,mean,inv,q,b,threshold,gain)
        arrays={'labels':CLASSES,'mean':mean,'inv':inv,'threshold':np.float32(threshold),'shape':shape}
        for i,((w,s),bias) in enumerate(zip(q,b),1):arrays.update({f'w{i}':w,f's{i}':s,f'b{i}':bias})
        np.savez_compressed(out/'voice_model.npz',**arrays)
        print('Resultados y candidato (NO se modifica firmware actual):',out.resolve(),flush=True)
        if not best['ok']:print('AVISO: validacion insuficiente. No usar para ejecutar jugadas autonomamente.',flush=True)
if __name__=='__main__':main()
