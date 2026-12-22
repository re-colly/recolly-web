"use client";

import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { api } from "@/lib/api";
import type { Channel } from "@/lib/contract";
import { qk } from "@/lib/queries";
import { Button } from "@/components/ui/button";
import { Dialog } from "@/components/ui/dialog";
import { Field, Input } from "@/components/ui/input";
import { Notice } from "@/components/ui/misc";

export function ChannelSettingsDialog({ channel, open, onClose }: { channel: Channel; open: boolean; onClose: () => void }) {
  const [name, setName] = useState(channel.name);
  const [visibility, setVisibility] = useState(channel.visibility);
  const qc = useQueryClient();
  const update = useMutation({
    mutationFn: (patch: Partial<Channel>) => api.updateChannel(channel.id, patch),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: qk.channels(channel.workspaceId) });
      onClose();
    },
  });
  const router = useRouter();
  const leave = useMutation({
    mutationFn: () => api.leaveChannel(channel.id),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: qk.channels(channel.workspaceId) });
      onClose();
      router.push(`/w/${channel.workspaceId}`);
    },
  });
  return (
    <Dialog open={open} onClose={onClose} title={`#${channel.name} settings`}>
      {(update.error ?? leave.error) && <Notice tone="danger" className="mb-4">{(update.error ?? leave.error)!.message}</Notice>}
      <form
        className="space-y-4"
        onSubmit={(e) => {
          e.preventDefault();
          update.mutate({ name, visibility });
        }}
      >
        <Field label="Name">
          <Input value={name} onChange={(e) => setName(e.target.value)} />
        </Field>
        <Field label="Visibility" hint="Changing to restricted removes access for people who are not channel members.">
          <select
            value={visibility}
            onChange={(e) => setVisibility(e.target.value as Channel["visibility"])}
            className="h-10 w-full rounded-lg border border-line bg-canvas px-3 text-sm"
          >
            <option value="public">Everyone in the workspace</option>
            <option value="restricted">Only people you add</option>
          </select>
        </Field>
        <div className="flex items-center justify-between gap-2 pt-2">
          <div className="flex gap-1">
            {channel.isMember && (
              <Button type="button" variant="ghost" loading={leave.isPending} onClick={() => leave.mutate()}>
                Leave
              </Button>
            )}
            <Button
              type="button"
              variant="ghost"
              className="text-danger"
              onClick={() => update.mutate({ archivedAt: channel.archivedAt ? null : new Date().toISOString() })}
            >
              {channel.archivedAt ? "Unarchive" : "Archive"}
            </Button>
          </div>
          <div className="flex gap-2">
            <Button type="button" variant="secondary" onClick={onClose}>
              Cancel
            </Button>
            <Button type="submit" loading={update.isPending}>
              Save
            </Button>
          </div>
        </div>
      </form>
    </Dialog>
  );
}
