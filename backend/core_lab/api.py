from fastapi import APIRouter, HTTPException
from pydantic import ValidationError
from ..schemas import RunRequest
from .catalog import IDS, ROOT, catalog
from .models import CORE_MODEL_VERSION, run, verification

router=APIRouter(prefix='/api/core-lab',tags=['Core experiments'])


@router.get('/experiments')
def experiments():return dict(model_version=CORE_MODEL_VERSION,experiments=catalog())


@router.post('/simulations/{id}/run')
def simulation(id:str,body:RunRequest):
    if id not in IDS:raise HTTPException(404,'Unknown core experiment')
    try:result=run(id,body.parameters)
    except (ValidationError,ValueError) as error:raise HTTPException(422,'Parameters are outside the supported scientific schema.') from error
    if result is None:return dict(experiment=id,model_version=CORE_MODEL_VERSION,parameters=body.parameters,solver=None,note='Structural educational model; no biochemical dynamics solver.')
    result['verification']=verification(result)
    return result
