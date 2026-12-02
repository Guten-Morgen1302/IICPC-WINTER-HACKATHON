import { z } from "zod";
import express from 'express';
const path = require("path");

export interface Item {
  id: string;
  label: string; // a } in a comment
}

export type Id = string;

export enum Kind { A, B }

const template = `{ not a block ${"}"} `;

export class Store {
  private items: Item[] = [];

  add(item: Item): void {
    this.items.push(item);
  }

  async find(id: Id): Promise<Item | undefined> {
    return this.items.find((i) => i.id === id);
  }
}

export function makeStore(): Store {
  return new Store();
}

export const parse = (raw: string): Item => z.object({ id: z.string(), label: z.string() }).parse(JSON.parse(raw));

const short = (x: number) => x + 1;
