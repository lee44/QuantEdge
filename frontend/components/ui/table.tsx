import * as React from "react";
import { cn } from "@/lib/utils";
export const Table = ({ className, ...props }: React.ComponentProps<"table">) => <div className="relative w-full overflow-auto"><table className={cn("w-full caption-bottom text-sm", className)} {...props} /></div>;
export const TableHeader = (props: React.ComponentProps<"thead">) => <thead {...props} />;
export const TableBody = (props: React.ComponentProps<"tbody">) => <tbody {...props} />;
export const TableRow = ({ className, ...props }: React.ComponentProps<"tr">) => <tr className={cn("border-b border-[#17222e]", className)} {...props} />;
export const TableHead = ({ className, ...props }: React.ComponentProps<"th">) => <th className={cn("h-11 px-3 text-left text-xs font-medium text-[#7f91a5]", className)} {...props} />;
export const TableCell = ({ className, ...props }: React.ComponentProps<"td">) => <td className={cn("p-3", className)} {...props} />;
