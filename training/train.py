"""Train on separate Jigsaw-format splits; tune exclusively on validation."""
import argparse
import hashlib
import json
import time
from pathlib import Path
import numpy as np
import pandas as pd
from sklearn.metrics import precision_recall_fscore_support, f1_score
from sklearn.pipeline import Pipeline, FeatureUnion
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.multiclass import OneVsRestClassifier
from sklearn.linear_model import LogisticRegression
import joblib

LABELS=['toxic','severe_toxic','obscene','threat','insult','identity_hate']
def load(path):
    df=pd.read_csv(path).dropna(subset=['comment_text']).reset_index(drop=True)
    if not all(l in df for l in LABELS): raise ValueError('CSV requires comment_text and six Jigsaw labels')
    if not df[LABELS].isin([0,1]).all().all(): raise ValueError('All labels must be 0/1; remove unlabeled test rows (-1)')
    return df
def metrics(y,p,thresholds):
    pred=p>=thresholds;truth=y.any(axis=1);flag=pred.any(axis=1)
    precision,recall,f1,_=precision_recall_fscore_support(y,pred,average=None,zero_division=0)
    return {'macro_f1':float(f1_score(y,pred,average='macro',zero_division=0)),'micro_f1':float(f1_score(y,pred,average='micro',zero_division=0)),'any_toxic_recall':float((truth&flag).sum()/max(1,truth.sum())),'human_review_rate':float(flag.mean()),'non_toxic_fpr':float((~truth&flag).sum()/max(1,(~truth).sum())),'per_label':{l:{'precision':float(precision[i]),'recall':float(recall[i]),'f1':float(f1[i]),'false_negatives':int(((y[:,i]==1)&(~pred[:,i])).sum()),'support':int(y[:,i].sum())} for i,l in enumerate(LABELS)}}
def tune(y,p):
    base=np.array([max(np.linspace(.05,.9,18),key=lambda t:f1_score(y[:,i],p[:,i]>=t,zero_division=0)) for i in range(6)])
    candidates=[]
    for multiplier in np.linspace(.2,2,50):
        t=np.clip(base*multiplier,.01,.99);m=metrics(y,p,t)
        feasible=m['any_toxic_recall']>=.85 and m['human_review_rate']<=.30
        candidates.append((feasible,m['micro_f1'] if feasible else m['any_toxic_recall']-max(0,m['human_review_rate']-.3),t,m))
    feasible,_,t,m=max(candidates,key=lambda x:(x[0],x[1]));return t,m,bool(feasible)

def main():
    ap=argparse.ArgumentParser();ap.add_argument('--mode',choices=['baseline','distilbert'],required=True)
    for name in ['train','validation','test','output']:ap.add_argument('--'+name,required=True)
    ap.add_argument('--epochs',type=int,default=3);ap.add_argument('--batch-size',type=int,default=8);ap.add_argument('--max-tokens',type=int,default=512);ap.add_argument('--base-model',default='distilbert/distilbert-base-uncased')
    args=ap.parse_args();out=Path(args.output)
    if out.exists() and any(out.iterdir()): raise SystemExit('Output must be empty. Use a new version directory.')
    out.mkdir(parents=True,exist_ok=True)
    train,val,test=map(load,[args.train,args.validation,args.test])
    sets=[set(df.comment_text.astype(str).str.strip().str.lower()) for df in [train,val,test]]
    if any(sets[i]&sets[j] for i,j in [(0,1),(0,2),(1,2)]): raise SystemExit('Text overlap between splits. Fix leakage before training.')
    if any(train[l].nunique()!=2 for l in LABELS): raise SystemExit('Training needs positive and negative examples for every label.')
    yv=val[LABELS].to_numpy();yt=test[LABELS].to_numpy()
    if args.mode=='baseline':
        model=Pipeline([('features',FeatureUnion([('word',TfidfVectorizer(ngram_range=(1,2),max_features=80000,sublinear_tf=True)),('char',TfidfVectorizer(analyzer='char',ngram_range=(3,5),max_features=100000,sublinear_tf=True))])),('classifier',OneVsRestClassifier(LogisticRegression(max_iter=1000,C=2,solver='liblinear'),n_jobs=1))])
        model.fit(train.comment_text,train[LABELS]);pv=model.predict_proba(val.comment_text);pt=model.predict_proba(test.comment_text)
        joblib.dump(model,out/'model.joblib')
    else:
        import torch
        from torch.utils.data import Dataset
        from transformers import AutoTokenizer,AutoModelForSequenceClassification,Trainer,TrainingArguments,set_seed
        set_seed(42);tokenizer=AutoTokenizer.from_pretrained(args.base_model)
        class Comments(Dataset):
            def __init__(self,df):self.df=df
            def __len__(self):return len(self.df)
            def __getitem__(self,i):
                r=self.df.iloc[i];encoded=tokenizer(r.comment_text,truncation=False,padding='max_length',max_length=args.max_tokens)
                if len(encoded['input_ids'])>args.max_tokens: raise ValueError('Overlength training row. Filter/document exclusions explicitly; no silent truncation.')
                return {**{k:torch.tensor(v) for k,v in encoded.items()},'labels':torch.tensor(r[LABELS].to_numpy(dtype='float32'))}
        model=AutoModelForSequenceClassification.from_pretrained(args.base_model,num_labels=6,problem_type='multi_label_classification',id2label=dict(enumerate(LABELS)),label2id={l:i for i,l in enumerate(LABELS)})
        training=TrainingArguments(output_dir=str(out/'checkpoints'),num_train_epochs=args.epochs,per_device_train_batch_size=args.batch_size,per_device_eval_batch_size=args.batch_size,learning_rate=2e-5,weight_decay=.01,save_strategy='no',report_to=[],seed=42)
        trainer=Trainer(model=model,args=training,train_dataset=Comments(train))
        trainer.train();pv=1/(1+np.exp(-trainer.predict(Comments(val)).predictions));pt=1/(1+np.exp(-trainer.predict(Comments(test)).predictions))
        model.save_pretrained(out);tokenizer.save_pretrained(out)
    thresholds,validation,feasible=tune(yv,pv);test_metrics=metrics(yt,pt,thresholds)
    version=args.mode+'-'+time.strftime('%Y%m%d-%H%M%S')
    result={'model_version':version,'threshold_version':version+'-thresholds','mode':args.mode,'labels':LABELS,'max_tokens':args.max_tokens,'thresholds':dict(zip(LABELS,map(float,thresholds))),'validation_targets_met':feasible,'validation':validation,'test':test_metrics,'split_sizes':{'train':len(train),'validation':len(val),'test':len(test)},'split_sha256':{n:hashlib.sha256(Path(p).read_bytes()).hexdigest() for n,p in [('train',args.train),('validation',args.validation),('test',args.test)]}}
    (out/'manifest.json').write_text(json.dumps(result,indent=2),encoding='utf-8')
    print(json.dumps(result,indent=2));print('No quality targets are assumed achieved. Review manifest before promoting this version.')
if __name__=='__main__':main()
