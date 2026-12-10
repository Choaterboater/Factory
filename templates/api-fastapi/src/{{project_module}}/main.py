"""HTTP entry point for {{project_title}} ({{customer}})."""

from fastapi import FastAPI, HTTPException, status

from . import __version__
from .models import Item, ItemCreate
from .store import ItemStore

app = FastAPI(
    title="{{project_title}}",
    description="{{description}}",
    version=__version__,
)
store = ItemStore()


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok", "version": __version__}


@app.get("/items", response_model=list[Item])
def list_items() -> list[Item]:
    return store.list()


@app.post("/items", response_model=Item, status_code=status.HTTP_201_CREATED)
def create_item(payload: ItemCreate) -> Item:
    return store.create(payload)


@app.get("/items/{item_id}", response_model=Item)
def get_item(item_id: int) -> Item:
    item = store.get(item_id)
    if item is None:
        raise HTTPException(status_code=404, detail="item not found")
    return item


@app.delete("/items/{item_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_item(item_id: int) -> None:
    if not store.delete(item_id):
        raise HTTPException(status_code=404, detail="item not found")
