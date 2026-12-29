"""Private-network HTTPS ingress exposing only the Kino video API."""

import contextlib
import os
from uuid import UUID

import httpx
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import Response, StreamingResponse
from starlette.middleware.trustedhost import TrustedHostMiddleware

request_headers = ('authorization','content-type','idempotency-key','range','if-range')
response_headers = ('content-type','content-length','content-range','accept-ranges','content-disposition','etag','last-modified','retry-after')


@contextlib.asynccontextmanager
async def lifespan(app):
    async with httpx.AsyncClient(base_url='http://127.0.0.1:18080',trust_env=False,timeout=30) as client:
        app.state.backend = client
        yield


app = FastAPI(lifespan=lifespan,docs_url=None,redoc_url=None,openapi_url=None)
app.add_middleware(TrustedHostMiddleware,allowed_hosts=os.getenv('VIDEO_API_HOST','10.86.82.101').split(','))


async def forward(request, path):
    body = bytearray()
    if request.method == 'POST':
        async for chunk in request.stream():
            if len(body) + len(chunk) > 65536:
                raise HTTPException(413,'Video request exceeds 64 KiB')
            body.extend(chunk)
    headers = {name:request.headers[name] for name in request_headers if name in request.headers}
    client = app.state.backend
    upstream = client.build_request(request.method,path,headers=headers,content=bytes(body) if body else None)
    try:
        result = await client.send(upstream,stream=True)
    except httpx.RequestError as exc:
        raise HTTPException(503,'Video queue unavailable') from exc
    outgoing = {name:result.headers[name] for name in response_headers if name in result.headers}
    outgoing['Cache-Control'] = 'private, no-store'
    if result.status_code >= 400 or 'video/mp4' not in result.headers.get('content-type',''):
        try:
            content = await result.aread()
            return Response(content,status_code=result.status_code,headers=outgoing)
        finally:
            await result.aclose()

    async def stream():
        try:
            async for chunk in result.aiter_raw():
                yield chunk
        finally:
            await result.aclose()

    return StreamingResponse(stream(),status_code=result.status_code,headers=outgoing)


@app.post('/v1/video/jobs')
async def video_submit(request: Request):
    return await forward(request,'/v1/video/jobs')


@app.get('/v1/video/jobs/{job_id}')
async def video_status(job_id: UUID, request: Request):
    return await forward(request,f'/v1/video/jobs/{job_id}')


@app.get('/v1/video/jobs/{job_id}/download')
async def video_download(job_id: UUID, request: Request):
    return await forward(request,f'/v1/video/jobs/{job_id}/download')
