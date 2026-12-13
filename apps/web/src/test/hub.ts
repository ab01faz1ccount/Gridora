import { screen, within } from "@testing-library/react";
import type { UserEvent } from "@testing-library/user-event";

/** Opens "Work with data" and returns its dialog. */
export async function openHub(user: UserEvent): Promise<HTMLElement> {
  await user.click(await screen.findByRole("button", { name: "Work with data" }));
  return screen.findByRole("dialog", { name: "Work with data" });
}

/** Opens "Work with data" and runs the task (or data operation) whose label is `name`. */
export async function pickTask(user: UserEvent, name: string): Promise<void> {
  const dialog = await openHub(user);
  const escaped = name.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
  await user.click(await within(dialog).findByRole("button", { name: new RegExp(`^${escaped}( |$)`) }));
}
