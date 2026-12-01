"""Repository-independent scientific discovery boundary. No generated code or paid providers."""
from typing import Protocol
from .contracts import BiologicalContext,ScientificAsset

class ScientificAssetProvider(Protocol):
    name:str
    def discover_assets(self,required:BiologicalContext)->dict: ...
    def describe(self,id:str)->dict: ...
    def retrieve_asset(self,entry:dict,file_id:int)->ScientificAsset: ...

class DiscoveryRequired(Exception):
    def __init__(self,detail):self.detail=detail
