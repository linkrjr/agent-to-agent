import { beforeEach, describe, expect, it } from "vitest";
import { add, button, input, items, mount, submit, texts, type } from "./helpers";

beforeEach(() => {
  localStorage.clear();
});

describe("adding todos", () => {
  it("AC1: adds a not-done todo at the bottom and clears the input", () => {
    const root = mount();
    add(root, "Buy oat milk");
    add(root, "Call Maya");

    expect(texts(root)).toEqual(["Buy oat milk", "Call Maya"]);
    const boxes = root.querySelectorAll<HTMLInputElement>('li input[type="checkbox"]');
    expect([...boxes].map((b) => b.checked)).toEqual([false, false]);
    expect(input(root).value).toBe("");
  });

  it("AC1: the Add button is a submit button of the same form as the input", () => {
    const root = mount();
    const addButton = button(root, "Add");
    expect(addButton.type).toBe("submit");
    expect(addButton.form).toBe(input(root).form);
  });

  it("AC1: the input has the placeholder and is focused on load", () => {
    const root = mount();
    expect(input(root).placeholder).toBe("What needs doing?");
    expect(document.activeElement).toBe(input(root));
  });

  it("AC2: trims leading and trailing whitespace", () => {
    const root = mount();
    add(root, "   walk the dog \t ");
    expect(texts(root)).toEqual(["walk the dog"]);
  });

  it("AC2: blank input adds nothing and shows no error", () => {
    const root = mount();
    add(root, "   ");
    add(root, "");
    expect(items(root)).toHaveLength(0);
    expect(root.querySelector('[role="alert"]')).toBeNull();
    expect(root.textContent).toContain("Nothing to do yet");
  });

  it("AC3: input accepts at most 200 characters", () => {
    const root = mount();
    expect(input(root).maxLength).toBe(200);
  });

  it("AC3: a 200-character todo is added and shown in full", () => {
    const root = mount();
    const long = "x".repeat(200);
    add(root, long);
    expect(texts(root)).toEqual([long]);
  });

  it("AC14: submitting is default-prevented so the page never reloads", () => {
    const root = mount();
    type(root, "a");
    expect(submit(root)).toBe(true);
    type(root, "  ");
    expect(submit(root)).toBe(true);
  });
});

describe("empty state", () => {
  it("AC10: with no todos the list area shows 'Nothing to do yet'", () => {
    const root = mount();
    expect(root.textContent).toContain("Nothing to do yet");
    add(root, "one");
    expect(root.textContent).not.toContain("Nothing to do yet");
  });
});
