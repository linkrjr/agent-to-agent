import { mountApp } from "../src/app";

export function mount(): HTMLElement {
  document.body.innerHTML = '<div id="app"></div>';
  const root = document.getElementById("app") as HTMLElement;
  mountApp(root);
  return root;
}

export function input(root: HTMLElement): HTMLInputElement {
  return root.querySelector<HTMLInputElement>('input[type="text"]')!;
}

export function type(root: HTMLElement, text: string): void {
  const el = input(root);
  el.value = text;
  el.dispatchEvent(new Event("input", { bubbles: true }));
}

/** Submit the add form the way both Enter and the Add button do. */
export function submit(root: HTMLElement): boolean {
  const form = root.querySelector("form")!;
  const ev = new Event("submit", { bubbles: true, cancelable: true });
  form.dispatchEvent(ev);
  return ev.defaultPrevented;
}

export function add(root: HTMLElement, text: string): void {
  type(root, text);
  submit(root);
}

export function click(el: Element | null): void {
  (el as HTMLElement).click();
}

export function items(root: HTMLElement): HTMLElement[] {
  return [...root.querySelectorAll<HTMLElement>("ul li")];
}

export function texts(root: HTMLElement): string[] {
  return items(root).map((li) => li.querySelector(".todo-text")!.textContent ?? "");
}

export function button(root: HTMLElement, name: string): HTMLButtonElement {
  const found = [...root.querySelectorAll<HTMLButtonElement>("button")].find(
    (b) => b.textContent?.trim() === name,
  );
  if (!found) throw new Error(`no button "${name}"`);
  return found;
}
