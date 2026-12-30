"use client";

import { useQuery } from "@tanstack/react-query";
import { api } from "@/api/browser";
import { unwrap } from "@/api/problem";
import { Button } from "@/components/ui/button";
import { Dialog } from "@/components/ui/dialog";
import { QrCode } from "@/components/ui/qr-code";
import { useHere } from "../shell/context";

type Props = { open: boolean; onOpenChange: (open: boolean) => void };

export function PhoneDialog({ open, onOpenChange }: Props) {
  return (
    <Dialog
      open={open}
      onOpenChange={onOpenChange}
      title="Use it on your phone"
      description="Open the Kitroom app and point the camera at this code. It signs you in, without a password."
    >
      <Code />
    </Dialog>
  );
}

function Code() {
  const { me, publicApiUrl } = useHere();
  const link = useQuery({
    queryKey: ["phone-link"],
    queryFn: () => unwrap(api.POST("/api/v1/phone-link/")),
    // A code works for two minutes. This one is replaced a little before that.
    refetchInterval: 100_000,
    staleTime: 0,
    gcTime: 0,
  });
  if (link.isError) {
    return (
      <Button onClick={() => link.refetch()} busy={link.isFetching}>
        Get a new code
      </Button>
    );
  }
  // What comes after "#" never reaches a server, so the code can't end up in a log.
  const address = `${window.location.origin}/phone#${new URLSearchParams({
    server: publicApiUrl,
    code: link.data?.code ?? "",
  })}`;
  return (
    <div className="flex flex-col items-center gap-3">
      <div className="size-64 rounded-md bg-white">
        {link.data && <QrCode text={address} label="The code for your phone" className="size-64" />}
      </div>
      <p className="text-xs text-soft">
        Signs in as {me.full_name}. It works once, so don't share a photo of it.
      </p>
    </div>
  );
}
