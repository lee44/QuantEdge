import * as React from "react";
import { cn } from "@/lib/utils";

export const Input = React.forwardRef<HTMLInputElement, React.ComponentProps<"input">>(({ className, ...props }, ref) => (
  <input ref={ref} className={cn("flex h-10 w-full rounded-md border border-[#1d2a38] bg-[#080d14] px-3 py-2 text-sm text-[#e9f0f7] outline-none placeholder:text-[#586a7c] focus-visible:border-[#38d6c7] focus-visible:ring-1 focus-visible:ring-[#38d6c7] disabled:cursor-not-allowed disabled:opacity-50", className)} {...props} />
));
Input.displayName = "Input";
