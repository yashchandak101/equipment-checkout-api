"use client";

import { useMutation, useQuery } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { api } from "@/api/browser";
import { unwrap } from "@/api/problem";
import { queries, type ReportDays } from "@/api/queries";
import { Button } from "@/components/ui/button";
import { say, sayProblem } from "@/components/ui/messages";

/** A worker writes the file, so this asks for it, waits until it's there, and saves it. */
export function DownloadButton({ days }: { days: ReportDays }) {
  const [waitingFor, setWaitingFor] = useState<string | null>(null);
  const ask = useMutation({
    mutationFn: () => unwrap(api.POST("/api/v1/reports/workbooks/", { body: { days } })),
    onSuccess: ({ id }) => setWaitingFor(id),
    onError: sayProblem,
  });
  const { data: file } = useQuery({
    ...queries.workbook(waitingFor ?? ""),
    enabled: waitingFor !== null,
    refetchInterval: 1000,
  });

  useEffect(() => {
    if (!waitingFor || file?.id !== waitingFor || file.status === "WAITING") {
      return;
    }
    setWaitingFor(null);
    if (file.url) {
      // The storage says that it's a file to save, so this page stays where it is.
      window.location.assign(file.url);
    } else {
      say("The file couldn't be written", "Try again in a minute.");
    }
  }, [file, waitingFor]);

  const isBusy = ask.isPending || waitingFor !== null;
  return (
    <Button busy={isBusy} onClick={() => ask.mutate()}>
      {isBusy ? "Writing the file" : "Download as Excel"}
    </Button>
  );
}
