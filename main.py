from fastapi import FastAPI, UploadFile, File, HTTPException
from pydantic import BaseModel, Field
from typing import List, Optional
import random
import datetime
import os
from sqlalchemy import create_engine, Column, Integer,String, DateTime
from sqlalchemy.orm import sessionmaker, Session
from sqlalchemy.ext.declarative import declarative_base
from fastapi import Depends

from google_service import upload_file_from_memory

DATABASE_URL = "sqlite:///./inventory.db"
engine = create_engine(DATABASE_URL, connect_args={"check_same_thread":False})
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
Base = declarative_base()

app = FastAPI(
    title="QuickInventory API",
    description="API do zarządzania inwentarzem biurowym.",
    version="1.0.0"
)

@app.on_event("startup")
def create_db_and_tables():
    Base.metadata.create_all(bind=engine)

def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()

class DBItem(Base):
    __tablename__ = "items"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String, index=True)
    condition = Column(String)
    sticker_id = Column(String, unique=True, index=True)
    google_drive_url = Column(String)
    created_at = Column(DateTime, default=datetime.datetime.utcnow)

# Modele Danych Pydantic - definiują schemat danych przychodzących i wychodzących z API
class Item(BaseModel):
    id: int
    name: str
    condition: str
    sticker_id: str
    google_drive_url: str
    created_at: datetime.datetime

    class Config:
        from_attributes = True
        json_schema_extra = {
            "example": {
                "id": 1,
                "name": "Klawiatura mechaniczna",
                "condition": "Dobry",
                "sticker_id": "INV-12345",
                "google_drive_url": "https://drive.google.com/uc?id=example-id",
                "created_at": "2025-11-03T12:00:00Z"
            }
        }

class UpdateItem(BaseModel):
    name: Optional[str] = None
    condition: Optional[str] = None
    sticker_id: Optional[str] = None


# Ta funkcja symuluje analizę obrazu przez LLM.
# W przyszłości zostanie zastąpiona prawdziwą integracją z modelem AI.
def fake_analyze_image_with_llm(image_url: str) -> dict:
    """Symuluje analizę obrazu przez LLM i zwraca przykładowy opis."""
    print(f"Symulacja: Analiza obrazu z URL: {image_url}")
    descriptions = [
        {"name": "Mysz komputerowa", "condition": "Nowa", "sticker_id": f"ID-{random.randint(100, 999)}"},
        {"name": "Zszywacz biurowy", "condition": "Używany", "sticker_id": f"ID-{random.randint(100, 999)}"},
        {"name": "Monitor Dell 24 cale", "condition": "Dobry", "sticker_id": f"ID-{random.randint(100, 999)}"}
    ]
    return random.choice(descriptions)


@app.get("/")
def read_root():
    """Główny endpoint, zwraca powitalny komunikat."""
    return {"message": "Witaj w QuickInventory API!"}


@app.post("/items/", response_model=Item, status_code=201)
async def create_item(file: UploadFile = File(...),db: Session = Depends(get_db)):
    """
    Tworzy nowy wpis inwentarzowy na podstawie przesłanego zdjęcia.

    1.  Odbiera plik (zdjęcie).
    2.  Wysyła go do chmury (Google Drive).
    3.  Przekazuje link do zdjęcia modelowi AI do analizy (symulacja LLM).
    4.  Zapisuje wynik w bazie danych.
    5.  Zwraca utworzony obiekt.
    """
    contents = await file.read()

    folder_id = os.environ.get("GOOGLE_DRIVE_FOLDER_ID")
    try:
        file_id = upload_file_from_memory(
            file_content=contents,
            file_name=file.filename,
            folder_id=folder_id
        )
        google_drive_url = f"https://drive.google.com/uc?id={file_id}"
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Błąd podczas wysyłania pliku na Google Drive: {e}")

    item_description = fake_analyze_image_with_llm(image_url=google_drive_url)

    db_item = DBItem(
        name=item_description["name"],
        condition=item_description["condition"],
        sticker_id=item_description["sticker_id"],
        google_drive_url=google_drive_url,
        created_at=datetime.datetime.now()    
    )

    db.add(db_item)
    db.commit()
    db.refresh(db_item)
    
    return db_item


@app.get("/items/", response_model=List[Item])
def get_all_items(db: Session = Depends(get_db)):
    """
    Zwraca listę wszystkich przedmiotów w inwentarzu.
    """
    items = db.query(DBItem).all()
    return items

@app.put("/items/{item_id}", response_model=Item)
def update_item(item_id: int, item_update: UpdateItem, db: Session = Depends(get_db)):
    """
    Aktualizuje dane przedmiotu o podanym ID.
    """
    # Znajdź przedmiot w bazie danych
    db_item = db.query(DBItem).filter(DBItem.id == item_id).first()

    if db_item is None:
        # Jeśli nie ma przedmiotu o takim ID, zwróć błąd 404
        raise HTTPException(status_code=404, detail="Przedmiot nie znaleziony")

    # Pobierz dane do aktualizacji z modelu, usuwając pola, które nie zostały przesłane
    update_data = item_update.model_dump(exclude_unset=True)

    # Zaktualizuj pola w znalezionym obiekcie
    for key, value in update_data.items():
        setattr(db_item, key, value)
    
    db.commit()
    db.refresh(db_item)
    return db_item