from typing import Optional
from pydantic import BaseModel, Field

class ProcessRequest(BaseModel):
    file_id: str = None
    chunk_size: Optional[int] = Field(default=100, ge=1)
    overlap_size: Optional[int] = Field(default=20, ge=0)
    do_reset: Optional[int] = 0
    
