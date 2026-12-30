"use client";

import { Button } from "@/components/ui/button";
import { PageHeader } from "@/components/ui/page";

export default function PageError() {
  return (
    <>
      <PageHeader
        title="This page couldn't be loaded"
        lead="Kitroom's server didn't answer. Your equipment and history are safe."
      />
      <Button look="main" onClick={() => window.location.reload()}>
        Try again
      </Button>
    </>
  );
}
