from enum import Enum

class VectorDBEnums(Enum):
    QDRANT = "QDRANT"
    PGVECTOR = "PGVECTOR"
    
    
class DistanceMethodEnums(Enum):
    COSINE = "cosine"
    DOT = "dot"
    
class PgVectorTableSchemeEnums(Enum):
    ID = 'id'
    TEXT = 'text'
    VECTOR = 'vector'
    CHUNK_ID = 'chunk_id'
    METADATA = 'metadata'
    _PREFIX = 'pgvector'

class PgVectorDistanceMethodEnums(Enum):
    COSINE = "vector_cosine_ops"
    DOT = "vector_ip_ops"

class PgVectorIndexTypeEnums(Enum):
    HNSW = "hnsw" # A graph-based index designed for fast approximate nearest-neighbor search.
    IVFFLAT = "ivfflat" # Divides vectors into clusters and searches selected clusters.