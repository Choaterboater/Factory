export interface ItemInput {
  name: string;
  notes?: string;
}

export interface Item {
  id: number;
  name: string;
  notes: string;
}

/** In-memory storage. Replace with a database-backed implementation with the same methods. */
export class ItemStore {
  private items = new Map<number, Item>();
  private nextId = 1;

  list(): Item[] {
    return [...this.items.values()];
  }

  get(id: number): Item | undefined {
    return this.items.get(id);
  }

  create(input: ItemInput): Item {
    const item: Item = { id: this.nextId++, name: input.name, notes: input.notes ?? "" };
    this.items.set(item.id, item);
    return item;
  }

  delete(id: number): boolean {
    return this.items.delete(id);
  }
}
