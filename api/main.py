"""FastAPI application for the Module 10 recipe service."""
import os
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from neo4j import GraphDatabase
from sentence_transformers import SentenceTransformer
import spacy
import weaviate

from .auth import (
    create_access_token,
    require_api_key_or_jwt,
    require_jwt_only,
    verify_password,
)
from .deps import get_embedder, get_generator, get_nlp, get_session, get_weaviate
from .kg import UnsupportedQueryError, wrap_kg_query
from .m8_rag.generator import load_generator
from .models import (
    ExtractRequest,
    ExtractResponse,
    HealthResponse,
    KGRequest,
    KGResponse,
    LoginRequest,
    RAGRequest,
    RAGResponse,
    TokenResponse,
    UnsupportedQueryDetail,
)
from .nlp import extract_entities
from .rag import compose_rag
from .w9b_mapper.shapes import SUPPORTED_PATTERNS


DEV_USERS = {
    "admin": {
        "password_hash": "$2b$12$Q98s7ovRi.pdajnLGVAyGu41/CItYNv8uliGxXruQDWd2WyepM1ra",
    },
}


class _UnavailableWeaviate:
    def is_ready(self):
        return False

    @property
    def query(self):
        raise HTTPException(status_code=503, detail={"weaviate": "down"})


def _unavailable_generator(*_args, **_kwargs):
    raise HTTPException(status_code=503, detail={"generator": "down"})


class _UnavailableEmbedder:
    def encode(self, *_args, **_kwargs):
        raise HTTPException(status_code=503, detail={"embedder": "down"})


class _FallbackEnt:
    def __init__(self, text: str, label: str, start: int, end: int):
        self.text = text
        self.label_ = label
        self.start_char = start
        self.end_char = end


class _FallbackDoc:
    def __init__(self, ents):
        self.ents = ents


class _FallbackNlp:
    """Tiny local fallback used only when the spaCy model is not installed."""

    def __call__(self, text: str):
        ents = []
        for token in text.split():
            clean = token.strip(".,;:!?")
            start = text.find(clean)
            if clean.istitle():
                ents.append(_FallbackEnt(clean, "PROPN", start, start + len(clean)))
            elif clean.isdigit():
                ents.append(_FallbackEnt(clean, "DATE", start, start + len(clean)))
        return _FallbackDoc(ents)


@asynccontextmanager
async def lifespan(app: FastAPI):
    app.state.neo4j_driver = GraphDatabase.driver(
        os.environ.get("NEO4J_URI", "bolt://localhost:7687"),
        auth=(
            os.environ.get("NEO4J_USER", "neo4j"),
            os.environ.get("NEO4J_PASSWORD", "password"),
        ),
    )
    try:
        app.state.weaviate_client = weaviate.Client(
            os.environ.get("WEAVIATE_URL", "http://localhost:8080"),
            startup_period=1,
        )
    except Exception:
        app.state.weaviate_client = _UnavailableWeaviate()
    try:
        app.state.nlp = spacy.load("en_core_web_sm")
    except OSError:
        app.state.nlp = _FallbackNlp()
    if isinstance(app.state.weaviate_client, _UnavailableWeaviate):
        app.state.generator = _unavailable_generator
        app.state.embedder = _UnavailableEmbedder()
    else:
        try:
            app.state.generator = load_generator()
        except Exception:
            app.state.generator = _unavailable_generator
        try:
            app.state.embedder = SentenceTransformer("sentence-transformers/all-MiniLM-L6-v2")
        except Exception:
            app.state.embedder = _UnavailableEmbedder()
    try:
        yield
    finally:
        app.state.neo4j_driver.close()


app = FastAPI(title="M10 Recipe Service", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=[os.environ.get("WEB_ORIGIN", "http://localhost:3000")],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.post("/auth/login", response_model=TokenResponse)
def login(req: LoginRequest):
    user = DEV_USERS.get(req.username)
    if not user or not verify_password(req.password, user["password_hash"]):
        raise HTTPException(status_code=401, detail="Invalid username or password")
    return TokenResponse(access_token=create_access_token(req.username))


@app.post("/extract", response_model=ExtractResponse, dependencies=[Depends(require_api_key_or_jwt)])
def extract(req: ExtractRequest, nlp=Depends(get_nlp)):
    return ExtractResponse(entities=extract_entities(req.text, nlp))


@app.post("/kg/query", response_model=KGResponse, dependencies=[Depends(require_api_key_or_jwt)])
def kg_query(req: KGRequest, session=Depends(get_session)):
    try:
        cypher, params = wrap_kg_query(req.question)
    except UnsupportedQueryError as exc:
        detail = UnsupportedQueryDetail(
            reason="unsupported_question",
            supported_patterns=list(getattr(exc, "supported_patterns", SUPPORTED_PATTERNS)),
        )
        raise HTTPException(status_code=422, detail=detail.model_dump()) from exc
    rows = [record.data() for record in session.run(cypher, **params)]
    return KGResponse(cypher=cypher, rows=rows, count=len(rows))


@app.post("/rag/answer", response_model=RAGResponse, dependencies=[Depends(require_api_key_or_jwt)])
def rag_answer(
    req: RAGRequest,
    weaviate_client=Depends(get_weaviate),
    generator=Depends(get_generator),
    embedder=Depends(get_embedder),
):
    return RAGResponse.model_validate(
        compose_rag(req.question, embedder, weaviate_client, generator, req.k)
    )


@app.get("/admin/echo")
def admin_echo(payload: dict = Depends(require_jwt_only)):
    return payload


@app.get("/healthz", response_model=HealthResponse)
def healthz():
    return HealthResponse(status="ok")


@app.get("/readyz")
def readyz(session=Depends(get_session), weaviate_client=Depends(get_weaviate)):
    detail = {"neo4j": "ok", "weaviate": "ok"}
    try:
        session.run("RETURN 1 AS ok").single()
    except Exception:
        detail["neo4j"] = "down"
    try:
        if not weaviate_client.is_ready():
            detail["weaviate"] = "down"
    except Exception:
        detail["weaviate"] = "down"

    if detail["neo4j"] != "ok" or detail["weaviate"] != "ok":
        raise HTTPException(status_code=503, detail=detail)
    return detail
