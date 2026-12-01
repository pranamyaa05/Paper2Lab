from fastapi import APIRouter,HTTPException
from pydantic import ValidationError
from ..schemas import RunRequest
from .models import SCHEMAS,run
from .catalog import scene
router=APIRouter(prefix='/api/mechanics',tags=['Ideal mechanics'])
@router.get('/experiments')
def experiments():return [scene(id) for id in SCHEMAS]
@router.post('/{id}/run')
def simulation(id:str,body:RunRequest):
    if id not in SCHEMAS:raise HTTPException(404,'Unsupported mechanics solver')
    try:return run(id,body.parameters)
    except ValidationError as error:raise HTTPException(422,'Invalid mechanical parameters') from error
