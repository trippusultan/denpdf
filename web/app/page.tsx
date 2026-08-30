"use client";

import { Studio } from "../../src/features/denpdf/studio";
import { Toaster } from "sonner";

export default function Page() {
  return (
    <>
      <Studio />
      <Toaster position="bottom-left" richColors closeButton />
    </>
  );
}
