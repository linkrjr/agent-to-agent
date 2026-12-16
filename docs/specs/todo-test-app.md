# Todo test app

Type: FEATURE
Tech stack: Bun + TypeScript, Vite (frontend dev server and build), Vitest (tests), browser localStorage; no backend

## Problem
We need a small, self-contained app to exercise the Orca agent team pane: something with a few separable tasks an agent team can split, build and verify end to end. A one-page todo list is small enough to finish quickly and rich enough to produce several tasks, without touching the existing support-ticket services.

## User stories
- As a user, I can add a todo so that I can track something to do.
- As a user, I can mark a todo done or not done so that I can see my progress.
- As a user, I can delete a todo so that the list only holds what matters.
- As a user, I can filter the list by All, Active or Done so that I can focus on one group.
- As a user, I can clear all completed todos at once so that the list stays tidy.
- As a user, I can reload the page and still see my todos so that I don't lose them.

## Acceptance criteria
- AC1: Typing text and pressing Enter (or the Add button) adds a todo at the bottom of the list, not done, and clears the input.
- AC2: Leading and trailing whitespace is trimmed from new todo text; input that is empty after trimming adds nothing and shows no error.
- AC3: The input accepts at most 200 characters; a 200-character todo can be added and shown in full.
- AC4: Clicking a todo's checkbox toggles it between done and not done; a done todo is shown with strike-through text.
- AC5: Clicking a todo's delete button removes it from the list.
- AC6: The filter offers All, Active and Done; All is selected on page load. All shows every todo, Active only not-done todos, Done only done todos. The selected filter is visibly highlighted.
- AC7: A counter shows the number of not-done todos as "1 item left" (singular) or "N items left" (any other number, including "0 items left"), regardless of the selected filter.
- AC8: A "Clear completed" button removes every done todo; it is disabled when no todo is done.
- AC9: Todos (text, done state, order) survive a page reload. The selected filter is not saved.
- AC10: With no todos at all, the list area shows "Nothing to do yet".
- AC11: With todos present but none matching the selected filter, the list area shows "No todos match this filter".
- AC12: If saved data is unreadable (corrupt or wrong shape) or browser storage is unavailable, the app starts with an empty list and shows the notice "Saved todos could not be loaded" with a dismiss button; the app keeps working for the session.
- AC13: Dismissing the notice hides it; it does not reappear until the next page load that hits the same problem.
- AC14: Adding, toggling, deleting and clearing never reload the page.
- AC15: The existing agent A and agent B services, their tests and their behaviour are unchanged.
- AC16: The README has a short section explaining how to install, run and test the todo app.

## Detailed behaviour
One page, titled "Todos", with top to bottom:

1. **Notice area** (only when storage failed to load): the message "Saved todos could not be loaded" and a dismiss button.
2. **Add row**: a text input with placeholder "What needs doing?" and an Add button. Enter in the input does the same as Add. The input is focused on page load.
3. **List**: each todo shows a checkbox, its text and a delete button. Done todos have strike-through text. Order is the order they were added.
4. **Empty states** in the list area: "Nothing to do yet" when there are no todos; "No todos match this filter" when todos exist but none match the filter.
5. **Footer**: the "N items left" counter, the All / Active / Done filter, and the "Clear completed" button. The footer is shown even when the list is empty.

There is no loading state: the list is read from browser storage synchronously on page load. Every change is saved straight away. If saving fails (for example storage is full or unavailable), the change still applies on screen for the session; no extra message is shown beyond the load notice.

## Access and permissions
No accounts. Anyone who opens the page uses it. Data stays in that browser only.

## Business rules
- Todo text: trimmed; 1-200 characters after trimming; blank input is ignored.
- No limit on the number of todos.
- A new todo is not done.
- Default filter is All on every page load.
- Counter counts not-done todos across the whole list, not just the filtered view.

## Scope
- In scope: the single todo page, its tests, a short README section for running it, all as a standalone frontend project in its own new folder.
- Out of scope: editing todo text, reordering, due dates, priorities, multiple lists, accounts, server sync, sharing across browsers or devices, any change to the Python services.
- Must stay unchanged: agent A (API) and agent B, their configuration, databases, tests and documented behaviour.
