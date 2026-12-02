import { describe, expect, it, vi } from "vitest";
import { CrosshairBus, nearestIndexAtOrBefore, timeToString } from "./crosshair";

describe("timeToString", () => {
  it("accepts every time shape the chart library can report", () => {
    expect(timeToString("2026-11-27")).toBe("2026-11-27");
    expect(timeToString({ year: 2026, month: 3, day: 5 })).toBe("2026-03-05");
    expect(timeToString(Date.UTC(2026, 10, 27) / 1000)).toBe("2026-11-27");
    expect(timeToString(undefined)).toBeNull();
    expect(timeToString(null)).toBeNull();
  });
});

describe("nearestIndexAtOrBefore", () => {
  const weekly = ["2026-11-02", "2026-11-09", "2026-11-16", "2026-11-23"];
  it("lands a daily date on the weekly bar that contains it", () => {
    expect(nearestIndexAtOrBefore(weekly, "2026-11-11")).toBe(1); // Wednesday -> week starting the 9th
    expect(nearestIndexAtOrBefore(weekly, "2026-11-09")).toBe(1); // exact
    expect(nearestIndexAtOrBefore(weekly, "2026-11-27")).toBe(3); // after the last bar start
  });
  it("returns -1 before the first bar and for an empty series", () => {
    expect(nearestIndexAtOrBefore(weekly, "2026-10-30")).toBe(-1);
    expect(nearestIndexAtOrBefore([], "2026-11-11")).toBe(-1);
  });
  it("is correct across a long series", () => {
    const days = Array.from({ length: 3000 }, (_, i) => new Date(Date.UTC(2015, 0, 1 + i)).toISOString().slice(0, 10));
    for (const i of [0, 1, 1499, 2999]) expect(nearestIndexAtOrBefore(days, days[i])).toBe(i);
  });
});

describe("CrosshairBus", () => {
  it("delivers to every other panel but never back to the sender", () => {
    const bus = new CrosshairBus();
    const a = vi.fn();
    const b = vi.fn();
    const c = vi.fn();
    bus.subscribe("a", a);
    bus.subscribe("b", b);
    bus.subscribe("c", c);
    bus.publish("a", "2026-11-11");
    expect(a).not.toHaveBeenCalled();
    expect(b).toHaveBeenCalledWith("2026-11-11");
    expect(c).toHaveBeenCalledWith("2026-11-11");
  });
  it("de-duplicates identical consecutive positions and propagates leave (null)", () => {
    const bus = new CrosshairBus();
    const b = vi.fn();
    bus.subscribe("a", vi.fn());
    bus.subscribe("b", b);
    bus.publish("a", "2026-11-11");
    bus.publish("a", "2026-11-11");
    bus.publish("a", null);
    expect(b.mock.calls).toEqual([["2026-11-11"], [null]]);
  });
  it("delivers the same position again after reset (e.g. when linking is toggled)", () => {
    const bus = new CrosshairBus();
    const b = vi.fn();
    bus.subscribe("a", vi.fn());
    bus.subscribe("b", b);
    bus.publish("a", "2026-11-11");
    bus.reset();
    bus.publish("a", "2026-11-11");
    expect(b).toHaveBeenCalledTimes(2);
  });
  it("stops delivering after unsubscribe", () => {
    const bus = new CrosshairBus();
    const b = vi.fn();
    bus.subscribe("a", vi.fn());
    const off = bus.subscribe("b", b);
    off();
    bus.publish("a", "2026-11-11");
    expect(b).not.toHaveBeenCalled();
    expect(bus.size).toBe(1);
  });
});
