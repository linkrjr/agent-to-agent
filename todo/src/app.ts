export interface Todo {
  id: number;
  text: string;
  done: boolean;
}

export const MAX_LENGTH = 200;

function el<K extends keyof HTMLElementTagNameMap>(
  tag: K,
  props: Partial<HTMLElementTagNameMap[K]> & { class?: string } = {},
  ...children: (Node | string)[]
): HTMLElementTagNameMap[K] {
  const { class: className, ...rest } = props;
  const node = Object.assign(document.createElement(tag), rest);
  if (className) node.className = className;
  node.append(...children);
  return node;
}

export function mountApp(root: HTMLElement): void {
  let todos: Todo[] = [];
  let nextId = 1;
  let justAdded: number | null = null;

  const list = el("ul", { class: "todo-list" });
  const empty = el("p", { class: "empty" });
  const card = el("section", { class: "card" }, list, empty);

  const label = el("label", { class: "visually-hidden", htmlFor: "new-todo" }, "New todo");
  const field = el("input", {
    id: "new-todo",
    type: "text",
    placeholder: "What needs doing?",
    maxLength: MAX_LENGTH,
    autocomplete: "off",
  });
  const addButton = el("button", { type: "submit", class: "add" }, "Add");
  const form = el("form", { class: "add-row" }, label, field, addButton);

  form.addEventListener("submit", (event) => {
    event.preventDefault();
    const text = field.value.trim();
    if (!text) return;
    justAdded = nextId;
    todos = [...todos, { id: nextId++, text, done: false }];
    field.value = "";
    field.focus();
    render();
  });

  function renderItem(todo: Todo): HTMLLIElement {
    const checkbox = el("input", { type: "checkbox", checked: todo.done });
    const text = el("span", { class: "todo-text" }, todo.text);
    const remove = el("button", { type: "button", class: "delete" }, "×");
    remove.setAttribute("aria-label", `Delete ${todo.text}`);
    const classes = ["todo", todo.done && "done", todo.id === justAdded && "new"];
    return el("li", { class: classes.filter(Boolean).join(" ") }, checkbox, text, remove);
  }

  function render(): void {
    list.replaceChildren(...todos.map(renderItem));
    list.hidden = todos.length === 0;
    empty.hidden = todos.length > 0;
    empty.textContent = todos.length === 0 ? "Nothing to do yet" : "";
    justAdded = null;
  }

  root.replaceChildren(el("h1", {}, "Todos"), form, card);
  render();
  field.focus();
}
