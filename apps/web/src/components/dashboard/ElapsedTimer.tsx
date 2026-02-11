"use client";

import { useEffect, useState } from "react";
import { useSwarmStore } from "@/stores/swarmStore";

export default function ElapsedTimer() {
  const swarmStatus = useSwarmStore((s) => s.swarmStatus);
  const events = useSwarmStore((s) => s.events);

  const [elapsed, setElapsed] = useState(0);
  const [startTime, setStartTime] = useState<number | null>(null);

  // Capture start time when swarm begins
  useEffect(() => {
    if (swarmStatus === "planning" && startTime === null) {
      setStartTime(Date.now());
      setElapsed(0);
    }
    if (swarmStatus === "idle") {
      setStartTime(null);
      setElapsed(0);
    }
  }, [swarmStatus, startTime]);

  // Tick every second while running
  useEffect(() => {
    if (!startTime) return;
    const isRunning =
      swarmStatus !== "idle" &&
      swarmStatus !== "completed" &&
      swarmStatus !== "failed";

    if (!isRunning) return;

    const interval = setInterval(() => {
      setElapsed(Math.floor((Date.now() - startTime) / 1000));
    }, 1000);

    return () => clearInterval(interval);
  }, [startTime, swarmStatus]);

  // Freeze on completion/failure
  useEffect(() => {
    if (
      (swarmStatus === "completed" || swarmStatus === "failed") &&
      startTime
    ) {
      setElapsed(Math.floor((Date.now() - startTime) / 1000));
    }
  }, [swarmStatus, startTime]);

  if (!startTime) return null;

  const mins = Math.floor(elapsed / 60);
  const secs = elapsed % 60;
  const display = `${mins}:${secs.toString().padStart(2, "0")}`;

  return (
    <span className="text-xs font-mono text-muted-foreground tabular-nums">
      {display}
    </span>
  );
}
