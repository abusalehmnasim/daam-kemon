"use client";

import { useEffect, useState } from "react";

interface ProductPhotoProps {
  urls: string[];
  alt: string;
  className?: string;
  imgClassName?: string;
  priority?: boolean;
  width?: number;
  height?: number;
  fallbackLabel?: string;
}

export function ProductPhoto({
  urls,
  alt,
  className = "h-12 w-12",
  imgClassName = "",
  priority = false,
  width = 160,
  height = 160,
  fallbackLabel,
}: ProductPhotoProps) {
  const urlsKey = urls.join("|");
  const [index, setIndex] = useState(0);

  useEffect(() => {
    setIndex(0);
  }, [urlsKey]);

  const currentUrl = urls[index];

  if (!currentUrl) {
    const label = (fallbackLabel || alt || "·").trim().charAt(0).toUpperCase();
    return (
      <div
        className={`flex shrink-0 items-center justify-center rounded-xl border border-line bg-paper text-xs font-semibold uppercase text-muted ${className}`}
        aria-hidden={alt === "" ? true : undefined}
      >
        <span>{label}</span>
      </div>
    );
  }

  return (
    <div
      className={`flex shrink-0 items-center justify-center overflow-hidden rounded-xl border border-line bg-card p-1 ${className}`}
    >
      {/* eslint-disable-next-line @next/next/no-img-element -- scraped store-CDN pack-shots span arbitrary external hosts */}
      <img
        src={currentUrl}
        alt={alt}
        width={width}
        height={height}
        referrerPolicy="no-referrer"
        onError={() => setIndex((i) => i + 1)}
        className={`h-full w-full object-contain ${imgClassName}`}
        {...(priority
          ? ({ fetchPriority: "high" } as Record<string, string>)
          : { loading: "lazy" as const })}
      />
    </div>
  );
}
