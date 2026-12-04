from pydantic import BaseModel, Field
from typing import Optional

class PushRequest(BaseModel):
    do_reset: Optional[int] = 0
    
class SearchRequest(BaseModel):
    # an empty query cannot be embedded and a non-positive limit is invalid SQL
    text: str = Field(..., min_length=1)
    limit: Optional[int] = Field(default=5, ge=1)
    
