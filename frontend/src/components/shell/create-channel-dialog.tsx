"use client";

import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { api, ApiRequestError } from "@/lib/api";
import { qk } from "@/lib/queries";
import { Button } from "@/components/ui/button";
import { Dialog } from "@/components/ui/dialog";
import { Field, Input } from "@/components/ui/input";

export function CreateChannelDialog({ workspaceId, open, onClose }: { workspaceId: string; open: boolean; onClose: () => void }) {
  const [name, setName] = useState("");
  const [visibility, setVisibility] = useState<"public" | "restricted">("public");
  const qc = useQueryClient();
  const router = useRouter();
  const create = useMutation({
    mutationFn: () => api.createChannel(workspaceId, { name, visibility }),
    onSuccess: (ch) => {
      void qc.invalidateQueries({ queryKey: qk.channels(workspaceId) });
      setName("");
      onClose();
      router.push(`/w/${workspaceId}/c/${ch.id}`);
    },
  });
  const err = create.error instanceof ApiRequestError ? create.error : null;

  return (
    <Dialog open={open} onClose={onClose} title="Create a channel">
      <form
        className="space-y-4"
        onSubmit={(e) => {
          e.preventDefault();
          if (name.trim()) create.mutate();
        }}
      >
        <Field label="Name" error={err?.fields?.name ?? err?.message}>
          <Input value={name} onChange={(e) => setName(e.target.value)} placeholder="e.g. payments" autoFocus aria-invalid={!!err} />
        </Field>
        <fieldset className="space-y-2">
          <legend className="text-sm font-medium">Who can see it</legend>
          {(
            [
              ["public", "Everyone in the workspace", "Messages here become memory any member's agent can cite."],
              ["restricted", "Only people you add", "Only members of this channel can see it or get answers from it."],
            ] as const
          ).map(([v, title, hint]) => (
            <label key={v} className="flex cursor-pointer gap-3 rounded-lg border border-line p-3 has-checked:border-accent has-checked:bg-accent-soft">
              <input type="radio" name="vis" value={v} checked={visibility === v} onChange={() => setVisibility(v)} className="mt-1 accent-[var(--accent)]" />
              <span>
                <span className="block text-sm font-medium">{title}</span>
                <span className="block text-xs text-muted">{hint}</span>
              </span>
            </label>
          ))}
        </fieldset>
        <div className="flex justify-end gap-2">
          <Button type="button" variant="secondary" onClick={onClose}>
            Cancel
          </Button>
          <Button type="submit" loading={create.isPending} disabled={!name.trim()}>
            Create channel
          </Button>
        </div>
      </form>
    </Dialog>
  );
}
