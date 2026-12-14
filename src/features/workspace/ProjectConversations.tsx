import { useEffect, useRef, useState, type FormEvent } from "react";
import { Button } from "../../components/ui/Button";
import { Card } from "../../components/ui/Card";
import { ApiError } from "../../services/api";
import {
  createE2Conversation,
  createE2RequestId,
  getE2Task,
  listE2Conversations,
  listE2Messages,
  listE2TaskEvents,
  submitE2Message,
  type E2Conversation,
  type E2Message,
  type E2Task,
  type E2TaskEvent,
} from "../../services/e2";

interface ProjectConversationsProps {
  accessToken: string;
  userId: string;
  projectId: string;
  stateVersion: number | null;
}

function getErrorMessage(error: unknown): string {
  return error instanceof ApiError || error instanceof Error
    ? error.message
    : "The conversation request could not be completed.";
}

export function ProjectConversations({
  accessToken,
  userId,
  projectId,
  stateVersion,
}: ProjectConversationsProps) {
  const [conversations, setConversations] = useState<E2Conversation[]>([]);
  const [selectedConversationId, setSelectedConversationId] = useState("");
  const [messages, setMessages] = useState<E2Message[]>([]);
  const [task, setTask] = useState<E2Task | null>(null);
  const [events, setEvents] = useState<E2TaskEvent[]>([]);
  const [conversationError, setConversationError] = useState<string | null>(null);
  const [messageError, setMessageError] = useState<string | null>(null);
  const [taskError, setTaskError] = useState<string | null>(null);
  const [eventError, setEventError] = useState<string | null>(null);
  const [isLoadingConversations, setIsLoadingConversations] = useState(true);
  const [isLoadingMessages, setIsLoadingMessages] = useState(false);
  const [isCreatingConversation, setIsCreatingConversation] = useState(false);
  const [isSubmittingMessage, setIsSubmittingMessage] = useState(false);
  const [isRefreshingTask, setIsRefreshingTask] = useState(false);
  const [messageText, setMessageText] = useState("");
  const [reloadConversations, setReloadConversations] = useState(0);
  const [reloadMessages, setReloadMessages] = useState(0);
  const createRequestId = useRef<string | null>(null);
  const pendingMessage = useRef<{
    content: string;
    conversationId: string;
    stateVersion: number;
    requestId: string;
  } | null>(null);

  useEffect(() => {
    let active = true;
    setIsLoadingConversations(true);
    setConversationError(null);
    void listE2Conversations(accessToken, userId, projectId)
      .then((items) => {
        if (active) {
          setConversations(items);
          setSelectedConversationId((current) =>
            items.some((item) => item.id === current)
              ? current
              : (items[0]?.id ?? ""),
          );
        }
      })
      .catch((caughtError: unknown) => {
        if (active) {
          setConversationError(getErrorMessage(caughtError));
        }
      })
      .finally(() => {
        if (active) {
          setIsLoadingConversations(false);
        }
      });

    return () => {
      active = false;
    };
  }, [accessToken, projectId, reloadConversations, userId]);

  useEffect(() => {
    if (!selectedConversationId) {
      setMessages([]);
      setIsLoadingMessages(false);
      return;
    }

    let active = true;
    setIsLoadingMessages(true);
    setMessageError(null);
    void listE2Messages(
      accessToken,
      userId,
      projectId,
      selectedConversationId,
    )
      .then((items) => {
        if (active) {
          setMessages(items);
        }
      })
      .catch((caughtError: unknown) => {
        if (active) {
          setMessageError(getErrorMessage(caughtError));
        }
      })
      .finally(() => {
        if (active) {
          setIsLoadingMessages(false);
        }
      });

    return () => {
      active = false;
    };
  }, [
    accessToken,
    projectId,
    reloadMessages,
    selectedConversationId,
    userId,
  ]);

  async function handleCreateConversation() {
    setIsCreatingConversation(true);
    setConversationError(null);
    try {
      createRequestId.current ??= createE2RequestId();
      const conversation = await createE2Conversation(
        accessToken,
        userId,
        projectId,
        "Project conversation",
        createRequestId.current,
      );
      createRequestId.current = null;
      setConversations((current) => [
        conversation,
        ...current.filter((item) => item.id !== conversation.id),
      ]);
      setSelectedConversationId(conversation.id);
      setMessages([]);
      setTask(null);
      setEvents([]);
      setReloadConversations((count) => count + 1);
    } catch (caughtError) {
      setConversationError(getErrorMessage(caughtError));
    } finally {
      setIsCreatingConversation(false);
    }
  }

  async function handleSubmitMessage(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const content = messageText.trim();
    if (!selectedConversationId || !content || stateVersion === null) {
      return;
    }

    setIsSubmittingMessage(true);
    setMessageError(null);
    setTaskError(null);
    setEventError(null);
    try {
      if (
        pendingMessage.current?.content !== content ||
        pendingMessage.current.conversationId !== selectedConversationId ||
        pendingMessage.current.stateVersion !== stateVersion
      ) {
        pendingMessage.current = {
          content,
          conversationId: selectedConversationId,
          stateVersion,
          requestId: createE2RequestId(),
        };
      }
      const requestId = pendingMessage.current.requestId;
      const result = await submitE2Message(
        accessToken,
        userId,
        projectId,
        selectedConversationId,
        content,
        requestId,
        stateVersion,
      );
      pendingMessage.current = null;
      setMessageText("");
      setMessages((current) => [
        ...current.filter((item) => item.id !== result.user_message.id),
        result.user_message,
      ].sort((first, second) => first.position - second.position));
      setConversations((current) =>
        current.map((item) =>
          item.id === selectedConversationId
            ? {
                ...item,
                message_count: Math.max(
                  item.message_count,
                  result.user_message.position,
                ),
              }
            : item,
        ),
      );
      setTask(result.task);
      try {
        setEvents(
          await listE2TaskEvents(accessToken, userId, result.task.id),
        );
      } catch (caughtError) {
        setEventError(getErrorMessage(caughtError));
      }
    } catch (caughtError) {
      setMessageError(getErrorMessage(caughtError));
    } finally {
      setIsSubmittingMessage(false);
    }
  }

  async function handleRefreshTask() {
    if (!task) {
      return;
    }
    setIsRefreshingTask(true);
    setTaskError(null);
    setEventError(null);
    try {
      const [updatedTask, updatedEvents, updatedMessages] = await Promise.all([
        getE2Task(accessToken, userId, task.id),
        listE2TaskEvents(accessToken, userId, task.id),
        selectedConversationId
          ? listE2Messages(
              accessToken,
              userId,
              projectId,
              selectedConversationId,
            )
          : Promise.resolve(messages),
      ]);
      setTask(updatedTask);
      setEvents(updatedEvents);
      setMessages(updatedMessages);
    } catch (caughtError) {
      setTaskError(getErrorMessage(caughtError));
    } finally {
      setIsRefreshingTask(false);
    }
  }

  return (
    <Card className="p-5 sm:p-6">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <p className="text-xs font-semibold uppercase tracking-wide text-slate-500">
            E2 conversations
          </p>
          <h2 className="mt-1 text-lg font-semibold text-slate-950">
            Project conversation
          </h2>
          <p className="mt-1 max-w-2xl text-sm leading-6 text-slate-600">
            Messages are persisted and queued for processing. Submitting a
            message does not generate an assistant response; worker execution is
            not verified or available here.
          </p>
        </div>
        <Button
          disabled={isLoadingConversations || isCreatingConversation}
          onClick={() => setReloadConversations((count) => count + 1)}
          type="button"
          variant="secondary"
        >
          {isLoadingConversations ? "Refreshing…" : "Refresh conversations"}
        </Button>
        <Button
          disabled={isCreatingConversation}
          onClick={() => void handleCreateConversation()}
          type="button"
        >
          {isCreatingConversation ? "Creating…" : "New conversation"}
        </Button>
      </div>

      {conversationError && (
        <p className="mt-4 rounded-lg border border-rose-200 bg-rose-50 px-4 py-3 text-sm text-rose-800" role="alert">
          {conversationError}
        </p>
      )}

      {conversations.length > 0 && (
        <div className="mt-5 max-w-xl">
          <label
            className="mb-2 block text-sm font-medium text-slate-800"
            htmlFor="e2-conversation"
          >
            Conversation history
          </label>
          <select
            className="block w-full rounded-lg border border-slate-300 bg-white px-3 py-2.5 text-sm text-slate-900 focus:border-sky-700 focus:outline-none focus:ring-4 focus:ring-sky-700/10"
            id="e2-conversation"
            onChange={(event) => {
              setSelectedConversationId(event.currentTarget.value);
              setTask(null);
              setEvents([]);
            }}
            value={selectedConversationId}
          >
            {conversations.map((conversation) => (
              <option key={conversation.id} value={conversation.id}>
                {conversation.title} · {conversation.message_count} messages
              </option>
            ))}
          </select>
        </div>
      )}

      {isLoadingConversations && (
        <p className="mt-5 text-sm text-slate-600" role="status">
          Loading conversations…
        </p>
      )}
      {!isLoadingConversations && conversations.length === 0 && !conversationError && (
        <p className="mt-5 rounded-lg bg-slate-50 px-4 py-3 text-sm text-slate-600">
          No conversations yet. Create one to view history or submit a message.
        </p>
      )}

      {selectedConversationId && (
        <>
          <div
            aria-label="Messages"
            aria-live="polite"
            className="mt-5 max-h-[28rem] space-y-3 overflow-y-auto rounded-lg border border-slate-200 bg-slate-50 p-4"
            role="region"
          >
            {isLoadingMessages ? (
              <p className="text-sm text-slate-600" role="status">
                Loading messages…
              </p>
            ) : messages.length === 0 && !messageError ? (
              <p className="text-sm text-slate-600">No messages in this conversation yet.</p>
            ) : (
              messages.map((message) => (
                <article
                  className={`max-w-[90%] rounded-lg border px-4 py-3 ${
                    message.role === "user"
                      ? "ml-auto border-sky-200 bg-sky-50"
                      : "mr-auto border-slate-200 bg-white"
                  }`}
                  key={message.id}
                >
                  <p className="text-xs font-semibold uppercase tracking-wide text-slate-500">
                    {message.role === "user" ? "You" : "Assistant"}
                  </p>
                  <p className="mt-1 whitespace-pre-wrap text-sm leading-6 text-slate-800">
                    {message.content}
                  </p>
                </article>
              ))
            )}
          </div>

          {messageError && (
            <div className="mt-3">
              <p className="text-sm text-rose-800" role="alert">
                {messageError}
              </p>
              <Button
                className="mt-2"
                onClick={() => setReloadMessages((count) => count + 1)}
                type="button"
                variant="secondary"
              >
                Retry loading messages
              </Button>
            </div>
          )}
          <form className="mt-4 space-y-3" onSubmit={(event) => void handleSubmitMessage(event)}>
            <label
              className="block text-sm font-medium text-slate-800"
              htmlFor="e2-message"
            >
              Message
            </label>
            <textarea
              className="block min-h-24 w-full resize-y rounded-lg border border-slate-300 bg-white px-3.5 py-3 text-sm leading-6 text-slate-900 focus:border-sky-700 focus:outline-none focus:ring-4 focus:ring-sky-700/10 disabled:bg-slate-100"
              id="e2-message"
              maxLength={10000}
              onChange={(event) => setMessageText(event.currentTarget.value)}
              placeholder="Add a project requirement or question…"
              value={messageText}
            />
            {stateVersion === null && (
              <p className="text-sm text-amber-800" role="status">
                Message submission is unavailable until the canonical state
                version loads.
              </p>
            )}
            {messageError && (
              <p className="text-xs text-slate-600">
                Retrying unchanged content reuses its idempotency key.
              </p>
            )}
            <div className="flex justify-end">
              <Button
                disabled={
                  !messageText.trim() ||
                  stateVersion === null ||
                  isSubmittingMessage
                }
                type="submit"
              >
                {isSubmittingMessage ? "Submitting…" : "Submit message"}
              </Button>
            </div>
          </form>
        </>
      )}

      {task && (
        <section
          aria-label="Task status"
          className="mt-5 rounded-lg border border-slate-200 p-4"
        >
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div>
              <h3 className="text-sm font-semibold text-slate-900">
                Processing status: <span className="capitalize">{task.status.replaceAll("_", " ")}</span>
              </h3>
              <p className="mt-1 text-xs text-slate-500">
                {task.task_type.replaceAll("_", " ")} · task {task.id}
              </p>
            </div>
            <Button
              disabled={isRefreshingTask}
              onClick={() => void handleRefreshTask()}
              type="button"
              variant="secondary"
            >
              {isRefreshingTask ? "Refreshing…" : "Refresh status"}
            </Button>
          </div>
          {task.error_detail && (
            <p className="mt-3 text-sm text-rose-800" role="alert">
              {task.error_detail}
              {task.error_code ? ` (${task.error_code})` : ""}
            </p>
          )}
          {taskError && (
            <p className="mt-3 text-sm text-rose-800" role="alert">
              {taskError}
            </p>
          )}
          {eventError && (
            <p className="mt-3 text-sm text-rose-800" role="alert">
              {eventError}
            </p>
          )}
          <ol className="mt-4 space-y-2 border-l border-slate-200 pl-4">
            {events.map((item) => (
              <li className="text-sm text-slate-700" key={item.event_id}>
                <span className="font-medium">{item.stage.replaceAll("_", " ")}</span>
                <span className="text-slate-500"> · {item.event_type.replaceAll("_", " ")}</span>
                <time className="ml-2 text-xs text-slate-500">
                  {new Date(item.occurred_at).toLocaleString()}
                </time>
              </li>
            ))}
            {events.length === 0 && !eventError && (
              <li className="text-sm text-slate-500">No task events returned.</li>
            )}
          </ol>
        </section>
      )}
    </Card>
  );
}
