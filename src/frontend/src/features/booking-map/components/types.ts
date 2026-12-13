import type { AssistantCommand, CommandResult } from "@/features/assistant-widget/contracts/commands";

/** Every control in the panel talks to the agent through this one function. */
export type SendCommand = (command: AssistantCommand) => Promise<CommandResult> | void;
