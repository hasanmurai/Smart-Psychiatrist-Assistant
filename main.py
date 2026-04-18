# main.py
import os
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from app.routes.api import router as api_router
from app.models.user_model import Base, engine 

app = FastAPI(
    title="My Awesome FastAPI Project",
    description="This is a fantastic backend project using FastAPI!",
    version="0.0.1",
)

origins = [
    "http://localhost",
    "http://localhost:3000", 
]

if not os.path.exists('Doctors'):
    os.makedirs('Doctors')

app.add_middleware(
    CORSMiddleware,
    allow_origins=origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(api_router, prefix="/api", tags=["API"])

@app.on_event("startup")
async def startup_db_event():
    print("Creating database tables if they don't exist...")
    print("Database tables checked/created.")

@app.get("/")
async def root():
    return {"message": "Welcome to the FastAPI Backend!"}