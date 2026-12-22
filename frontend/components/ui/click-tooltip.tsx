"use client"

import * as React from "react"
import { createPortal } from "react-dom"
import { cn } from "@/lib/utils"

export interface ClickTooltipProps {
  "aria-label": string
  children: React.ReactNode
  content: React.ReactNode
  className?: string
  triggerClassName?: string
  asChild?: boolean
  disabled?: boolean
  clickOnly?: boolean
}

/** Provide a click-persistent tooltip that closes outside the control.
 *
 * Args:
 *   aria-label: Accessible name for the tooltip trigger.
 *   children: Trigger content, usually an information icon.
 *   content: Tooltip content shown while open.
 *   className: Optional classes for the positioned wrapper.
 *   triggerClassName: Optional classes for the trigger button.
 *   asChild: Preserve an existing control's click behavior and show help on hover.
 *   disabled: Hide the tooltip when its label is already visible.
 *   clickOnly: Open the tooltip only when its trigger is clicked.
 *
 * Returns:
 *   A keyboard-accessible click-to-toggle tooltip.
 */
export function ClickTooltip({ "aria-label": ariaLabel, children, content, className, triggerClassName, asChild = false, disabled = false, clickOnly = false }: ClickTooltipProps) {
  const [open, setOpen] = React.useState(false)
  const [pinned, setPinned] = React.useState(false)
  const [position, setPosition] = React.useState({ left: 0, top: 0, maxWidth: 384 })
  const rootRef = React.useRef<HTMLSpanElement>(null)
  const dialogRef = React.useRef<HTMLElement | null>(null)
  const tooltipRef = React.useRef<HTMLDivElement>(null)
  const closeTimer = React.useRef<ReturnType<typeof setTimeout> | null>(null)
  const showTooltip = (target: HTMLElement) => {
    if (closeTimer.current) clearTimeout(closeTimer.current)
    const rect = target.getBoundingClientRect()
    dialogRef.current = target.closest<HTMLElement>('[role="dialog"]')
    const dialogRect = dialogRef.current?.getBoundingClientRect()
    const containerWidth = dialogRect?.width ?? window.innerWidth
    const maxWidth = Math.max(0, Math.min(384, containerWidth - 32))
    const triggerLeft = rect.left - (dialogRect?.left ?? 0)
    const viewportLeft = dialogRect?.left ?? 0
    const viewportTop = dialogRect?.top ?? 0
    const triggerTop = rect.top - viewportTop
    const triggerBottom = rect.bottom - viewportTop
    const viewportHeight = dialogRect?.height ?? window.innerHeight
    const tooltipHeight = tooltipRef.current?.offsetHeight ?? 48
    const top = triggerTop - 8
    const clampedTop = top - tooltipHeight < 8 && triggerBottom + tooltipHeight + 8 <= viewportHeight - 8
      ? triggerBottom + 8 + tooltipHeight
      : Math.max(8 + tooltipHeight, Math.min(top, viewportHeight - 8))
    setPosition({
      left: Math.max(16, Math.min(triggerLeft, containerWidth - maxWidth - 16)),
      top: clampedTop,
      maxWidth,
    })
    setOpen(true)
  }

  React.useEffect(() => {
    if (!open) return
    const closeOnOutsideClick = (event: MouseEvent) => {
      const target = event.target as Node
      if (!rootRef.current?.contains(target) && !tooltipRef.current?.contains(target)) {
        if (closeTimer.current) clearTimeout(closeTimer.current)
        setOpen(false)
        setPinned(false)
      }
    }
    const closeOnEscape = (event: KeyboardEvent) => {
      if (event.key === "Escape") {
        if (closeTimer.current) clearTimeout(closeTimer.current)
        setOpen(false)
        setPinned(false)
      }
    }
    document.addEventListener("mousedown", closeOnOutsideClick)
    document.addEventListener("keydown", closeOnEscape)
    return () => {
      document.removeEventListener("mousedown", closeOnOutsideClick)
      document.removeEventListener("keydown", closeOnEscape)
    }
  }, [open])

  return (
    <span
      ref={rootRef}
      className={cn(asChild ? "contents" : "relative inline-flex", className)}
      onClick={(event) => {
        if (!asChild || disabled || !clickOnly) return
        if (open) {
          setPinned(false)
          setOpen(false)
        } else {
          setPinned(true)
          showTooltip((rootRef.current?.firstElementChild as HTMLElement | null) ?? event.currentTarget)
        }
      }}
      onMouseEnter={(event) => {
        if (!disabled && !clickOnly) showTooltip(asChild ? (rootRef.current?.firstElementChild as HTMLElement | null) ?? event.currentTarget : event.currentTarget)
      }}
      onMouseLeave={() => {
        if (!clickOnly && !pinned) closeTimer.current = setTimeout(() => setOpen(false), 250)
      }}
    >
      {asChild ? children : <button
        type="button"
        aria-label={ariaLabel}
        aria-expanded={open}
        aria-haspopup="dialog"
        onClick={(event) => {
          if (pinned) {
            setPinned(false)
            setOpen(false)
          } else {
            setPinned(true)
            showTooltip(event.currentTarget)
          }
        }}
        className={cn("inline-flex cursor-help rounded-sm focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#38d6c7]", triggerClassName)}
      >
        {children}
      </button>}
      {open && typeof document !== "undefined" && createPortal(
        <div
          ref={tooltipRef}
          role="tooltip"
          onMouseEnter={() => { if (!clickOnly && closeTimer.current) clearTimeout(closeTimer.current) }}
          onMouseLeave={() => {
            if (!clickOnly && !pinned) closeTimer.current = setTimeout(() => setOpen(false), 250)
          }}
          onMouseDown={(event) => event.stopPropagation()}
          onWheel={(event) => event.stopPropagation()}
          style={{ left: position.left, top: position.top, maxWidth: position.maxWidth }}
          className="fixed z-[100] max-h-80 w-96 max-w-[calc(100vw-2rem)] -translate-y-full overflow-y-auto rounded-md border border-[#26384d] bg-[#0d1724] p-3 text-left text-[11px] leading-4 text-[#c5d2df] shadow-xl"
        >
          {content}
        </div>,
        dialogRef.current ?? document.body,
      )}
    </span>
  )
}
