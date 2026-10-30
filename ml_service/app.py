import json
import re
import time
import secrets
from pathlib import Path
from contextlib import asynccontextmanager
from fastapi import FastAPI,HTTPException,Header,Depends
from pydantic import BaseModel,Field
from backend.config import settings
from backend.schemas import LABELS

model=None;tokenizer=None;manifest={};load_error=None
@asynccontextmanager
async def lifespan(app):
    global model,tokenizer,manifest,load_error
    try:
        if settings.ml_mode!='demo':
            path=Path(settings.model_dir);manifest=json.loads((path/'manifest.json').read_text())
            if manifest['labels']!=LABELS: raise ValueError('Label mapping mismatch')
            if settings.ml_mode=='baseline':
                import joblib
                model=joblib.load(path/'model.joblib')
            elif settings.ml_mode=='distilbert':
                from transformers import AutoTokenizer,AutoModelForSequenceClassification
                tokenizer=AutoTokenizer.from_pretrained(path,local_files_only=True)
                model=AutoModelForSequenceClassification.from_pretrained(path,local_files_only=True);model.eval()
            else: raise ValueError('Unsupported ML_MODE')
    except Exception as exc: load_error=type(exc).__name__
    yield

app=FastAPI(title='SafeSpace ML Inference',lifespan=lifespan)
class Input(BaseModel):
    comment_id:str
    content_version:int=1
    text:str=Field(min_length=1,max_length=1000)
def service_auth(authorization:str=Header(default='')):
    if not secrets.compare_digest(authorization,'Bearer '+settings.ml_service_token): raise HTTPException(401,'Service authentication required')
@app.get('/health')
def health():
    if load_error: raise HTTPException(503,'Model failed to load; check artifact and mode')
    return {'status':'ok','mode':settings.ml_mode,'model_version':manifest.get('model_version','demo-rules-v1')}

@app.post('/predict',dependencies=[Depends(service_auth)])
def predict(data:Input):
    start=time.perf_counter()
    if load_error: raise HTTPException(503,'Model not available')
    if len(data.text)>settings.max_comment_chars: raise HTTPException(422,'Input is too long; no truncation allowed')
    if settings.ml_mode=='demo':
        text=data.text.lower()
        patterns={'toxic':r'\b(idiot|stupid|moron|hate|kill)\b','severe_toxic':r'\b(kill|die)\b','obscene':r'\b(fuck|shit)\b','threat':r'\b(kill you|hurt you|shoot you)\b','insult':r'\b(idiot|stupid|moron)\b','identity_hate':r'\b(all immigrants|all women|all men).{0,30}\b(vermin|inferior|disgusting)\b'}
        scores={label:.91 if re.search(patterns[label],text) else .03 for label in LABELS}
        version='demo-rules-v1'
    elif settings.ml_mode=='baseline':
        scores=dict(zip(LABELS,map(float,model.predict_proba([data.text])[0])));version=manifest['model_version']
    else:
        import torch
        inputs=tokenizer(data.text,return_tensors='pt',truncation=False)
        if inputs['input_ids'].shape[1]>manifest.get('max_tokens',512): raise HTTPException(422,'Token limit exceeded; text was not truncated')
        with torch.inference_mode(): values=torch.sigmoid(model(**inputs).logits)[0].tolist()
        scores=dict(zip(LABELS,values));version=manifest['model_version']
    return {'scores':scores,'model_version':version,'content_version':data.content_version,'inference_ms':round((time.perf_counter()-start)*1000,2),'mode':settings.ml_mode}
