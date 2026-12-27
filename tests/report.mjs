// 파이썬과 비교할 계산 결과를 JSON으로 출력한다: node report.mjs <FIT 파일> <설정 JSON>
import { readFileSync } from "node:fs";
import { assess, highlights } from "../next/calc/assessment.js";
import { course, findClimbs } from "../next/calc/climbs.js";
import { FitFileError, parseFit } from "../next/calc/fit.js";
import { assignGears, diagnose, gearUsage } from "../next/calc/gears.js";
import {
  bestAverages, HEART_RATE_ZONES, intensity, perSecond, POWER_ZONES, zones,
} from "../next/calc/intensity.js";
import { range } from "../next/calc/num.js";
import { climbPacing, decoupling, ftpTooLow, halves } from "../next/calc/pacing.js";
import { balance, style } from "../next/calc/pedaling.js";
import {
  assessRun, bestEfforts, climbEffort, paceZones, runDecoupling, runHalves, runIntensity, runLaps,
  runningForm, runningTrack, thresholdTooSlow,
} from "../next/calc/running.js";
import { chartSeries, routePoints } from "../next/calc/series.js";
import { laps, stops, summarize, valueRange } from "../next/calc/summary.js";
import { buildTrack } from "../next/calc/track.js";

const file = readFileSync(process.argv[2]);
const { ftp, weight, maxHr, threshold, bike } = JSON.parse(process.argv[3]);

function report() {
  const ride = parseFit(file.buffer.slice(file.byteOffset, file.byteOffset + file.length));
  const track = buildTrack(ride.records);
  const climbs = findClimbs(track);
  const parts = halves(track);
  const drift = decoupling(parts);
  const gear = diagnose(track, climbs, bike);
  const ftpLow = ftpTooLow(track, ftp);
  const pedaling = style(track, ftp), sides = balance(track), pacing = climbPacing(track, climbs, ftp);
  const verdicts = assess({ gear, newCog: bike.newCog, pedaling, sides, pacing, parts, drift, ftpLow });
  const run = runningTrack(track);
  const runParts = runHalves(run);
  const runDrift = runDecoupling(run, runParts);
  const form = runningForm(run);
  const hills = climbEffort(run, climbs);
  const { moving, ...columns } = track;
  return {
    ride: { truncated: ride.truncated, totals: ride.totals, settings: ride.settings, sport: ride.sport },
    track: { ...columns, moving: Array.from(moving, Boolean) },
    summary: summarize(track, ride.totals),
    ranges: ["speed", "power", "heart_rate", "cadence", "grade", "temperature"].map(
      (name) => valueRange(track, name, name === "cadence"),
    ),
    laps: laps(track),
    stops: stops(track),
    climbs,
    course: course(track, climbs, stops(track)),
    intensity: intensity(track, ftp, weight),
    best_power: bestAverages(perSecond(track, "power")),
    power_zones: zones(perSecond(track, "power"), ftp, POWER_ZONES),
    heart_zones: zones(perSecond(track, "heart_rate"), maxHr, HEART_RATE_ZONES),
    halves: parts, drift, ftpLow, gear, pedaling, sides, pacing, verdicts,
    highlights: highlights(verdicts),
    usage: gearUsage(track, assignGears(track, bike), range(0, track.dt.length - 1)),
    series: ["power", "speed"].map((name) => chartSeries(track, track[name])),
    route: routePoints(track),
    run: {
      track: { cadence: run.cadence, step_length: run.step_length, flat_speed: run.flat_speed },
      intensity: runIntensity(run, threshold), slow: thresholdTooSlow(run, threshold),
      zones: paceZones(run, threshold), best: bestEfforts(run), drift: runDrift, form, hills,
      laps: runLaps(run), verdicts: assessRun(run, { parts: runParts, drift: runDrift, form, hills }),
    },
  };
}

let result;
try {
  result = report();
} catch (error) {
  if (!(error instanceof FitFileError)) throw error;
  result = { error: error.message };
}
// 타입 배열은 목록으로, NaN과 무한대는 null로 적는다
process.stdout.write(JSON.stringify(result, (_, value) => (ArrayBuffer.isView(value) ? Array.from(value) : value)));
