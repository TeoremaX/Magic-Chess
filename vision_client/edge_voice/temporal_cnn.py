"""A small trainable temporal CNN using NumPy/BLAS, no new framework dependency.
Weights use [kernel*in, out] layout shared with the C++ INT8 inference.
"""
import numpy as np
from numpy.lib.stride_tricks import sliding_window_view
from threadpoolctl import threadpool_limits

def conv(x,w,b,k):
    n,t,c=x.shape
    p=np.pad(x,((0,0),(k//2,k//2),(0,0)))
    col=sliding_window_view(p,k,axis=1).transpose(0,1,3,2).reshape(n*t,k*c)
    z=(col@w+b).reshape(n,t,-1)
    return z,col

def conv_back(d,col,w,xshape,k,back_input=True):
    n,t,c=xshape
    g=d.reshape(n*t,-1)
    dw=col.T@g;db=g.sum(0)
    if not back_input:return None,dw,db
    q=(g@w.T).reshape(n,t,k,c)
    dx=np.zeros((n,t+k-1,c),np.float32)
    for i in range(k):dx[:,i:i+t]+=q[:,:,i]
    return dx[:,k//2:k//2+t],dw,db

def pool(x):return x.reshape(x.shape[0],x.shape[1]//2,2,x.shape[2]).mean(2)
def unpool(x):return np.repeat(x*.5,2,axis=1)
def softmax(z):
    p=np.exp(z-z.max(1,keepdims=True));return p/p.sum(1,keepdims=True)

def forward(x,p,train=False,rng=None):
    w1,b1,w2,b2,w3,b3,w4,b4=p
    z1,c1=conv(x,w1,b1,5);a1=pool(np.maximum(z1,0))
    z2,c2=conv(a1,w2,b2,3);a2=pool(np.maximum(z2,0))
    flat=a2.reshape(len(x),-1)
    z3=flat@w3+b3;h=np.maximum(z3,0)
    mask=None
    if train:
        mask=(rng.random(h.shape)>.2).astype(np.float32)/.8;h=h*mask
    prob=softmax(h@w4+b4)
    return prob,(x.shape,z1,c1,a1.shape,z2,c2,a2.shape,flat,z3,h,mask)

def gradient(p,cache,d):
    w1,b1,w2,b2,w3,b3,w4,b4=p
    xshape,z1,c1,a1shape,z2,c2,a2shape,flat,z3,h,mask=cache
    dw4=h.T@d;db4=d.sum(0)
    dz3=d@w4.T
    if mask is not None:dz3*=mask
    dz3*=z3>0
    dw3=flat.T@dz3;db3=dz3.sum(0)
    dz2=unpool((dz3@w3.T).reshape(a2shape))*(z2>0)
    da1,dw2,db2=conv_back(dz2,c2,w2,a1shape,3)
    dz1=unpool(da1)*(z1>0)
    _,dw1,db1=conv_back(dz1,c1,w1,xshape,5,False)
    return [dw1,db1,dw2,db2,dw3,db3,dw4,db4]

def initial(shape,nclass,rng):
    c1,c2,h=shape;dims=[(5*24,c1),(3*c1,c2),(8*c2,h),(h,nclass)]
    p=[]
    for n,m in dims:p.extend([rng.normal(0,np.sqrt(2/n),(n,m)).astype(np.float32),np.zeros(m,np.float32)])
    return p

def quantized(p):
    from train_voice import quantize
    q=quantize(p[::2]);b=[x.copy() for x in p[1::2]]
    return q,b

def restore(q,b):
    return [v for (w,s),z in zip(q,b) for v in (w.astype(np.float32)*s,z)]

def predict(x,p):
    return np.concatenate([forward(x[i:i+64],p)[0] for i in range(0,len(x),64)])

def fit(x,y,weights,vx,vy,shape,epochs,seed):
    from sklearn.metrics import balanced_accuracy_score,log_loss
    rng=np.random.default_rng(seed);nclass=int(y.max())+1;p=initial(shape,nclass,rng)
    state=[np.zeros_like(a) for a in p];v=[np.zeros_like(a) for a in p];step=0;best=None;stale=0
    with threadpool_limits(limits=2,user_api='blas'):
        for epoch in range(1,epochs+1):
            order=rng.permutation(len(y));loss=0
            lr=.0015 if epoch<25 else .0007
            for i in range(0,len(order),48):
                ids=order[i:i+48];w=weights[ids];w=w/(w.sum()+1e-12)
                prob,cache=forward(x[ids],p,True,rng)
                loss-=float(np.sum(w*np.log(np.maximum(prob[np.arange(len(ids)),y[ids]],1e-8))))
                d=prob.copy();d[np.arange(len(ids)),y[ids]]-=1;d*=w[:,None]
                grads=gradient(p,cache,d);step+=1
                for j,(a,g) in enumerate(zip(p,grads)):
                    if j%2==0:g+=.0002*a
                    g=np.clip(g,-3,3)
                    state[j]=.9*state[j]+.1*g;v[j]=.999*v[j]+.001*g*g
                    a-=lr*(state[j]/(1-.9**step))/(np.sqrt(v[j]/(1-.999**step))+1e-8)
            q,b=quantized(p);probs=predict(vx,restore(q,b))
            ba=float(balanced_accuracy_score(vy,probs.argmax(1)));ce=float(log_loss(vy,probs,labels=np.arange(nclass)))
            score=(ba,-ce)
            if best is None or score>best['score']:
                best=dict(score=score,epoch=epoch,shape=shape,q=q,b=b);stale=0
            else:stale+=1
            if epoch==1 or epoch%5==0:print(f'CNN {shape} epoch {epoch}: validacion BA={ba:.3f} CE={ce:.3f}',flush=True)
            if epoch>=25 and stale>=15:break
    return best
