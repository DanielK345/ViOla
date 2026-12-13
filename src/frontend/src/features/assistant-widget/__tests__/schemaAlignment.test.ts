import { describe, expect, it } from "vitest";
import commandsRaw from "../../../../../../contracts/alosm.commands.v1.schema.json?raw";
import snapshotRaw from "../../../../../../contracts/alosm.booking_state.v2.schema.json?raw";
import { COMMAND_METHODS } from "../contracts/commands";
import {
  SNAPSHOT_STATUSES,
  VEHICLE_TYPES,
  addressSlotSchema,
  bookingResultSchema,
  bookingSnapshotSchema,
  handoffStateSchema,
  placeViewSchema,
  postBookingSupportSchema,
  quoteViewSchema,
  rideScheduleSchema,
  vehicleSlotSchema,
  voiceFailureSchema,
} from "../contracts/snapshot";

// The Python models generate these files. If a model changes and these types do not follow,
// this test fails before the widget silently drops a field.
const schema = JSON.parse(snapshotRaw);
const commands = JSON.parse(commandsRaw);

const keys = (shape: Record<string, unknown>) => Object.keys(shape).sort();
const props = (definition: { properties: Record<string, unknown> }) => Object.keys(definition.properties).sort();

describe("snapshot v2 types match the generated JSON Schema", () => {
  const cases: Array<[string, Record<string, unknown>, { properties: Record<string, unknown> }]> = [
    ["snapshot", bookingSnapshotSchema.shape, schema],
    ["AddressSlot", addressSlotSchema.shape, schema.$defs.AddressSlot],
    ["PlaceView", placeViewSchema.shape, schema.$defs.PlaceView],
    ["VehicleSlot", vehicleSlotSchema.shape, schema.$defs.VehicleSlot],
    ["QuoteView", quoteViewSchema.shape, schema.$defs.QuoteView],
    ["RideSchedule", rideScheduleSchema.shape, schema.$defs.RideSchedule],
    ["BookingResult", bookingResultSchema.shape, schema.$defs.BookingResult],
    ["HandoffState", handoffStateSchema.shape, schema.$defs.HandoffState],
    ["PostBookingSupportState", postBookingSupportSchema.shape, schema.$defs.PostBookingSupportState],
    ["VoiceFailure", voiceFailureSchema.shape, schema.$defs.VoiceFailure],
  ];

  it.each(cases)("%s has the same fields", (_name, shape, definition) => {
    expect(keys(shape)).toEqual(props(definition));
  });

  it("uses the same vehicle types and statuses", () => {
    expect([...VEHICLE_TYPES].sort()).toEqual([...schema.$defs.VehicleSlot.properties.selected.anyOf[0].enum].sort());
    expect([...SNAPSHOT_STATUSES].sort()).toEqual([...schema.properties.status.enum].sort());
  });
});

describe("commands match the generated JSON Schema", () => {
  it("lists exactly the same methods", () => {
    expect([...COMMAND_METHODS].sort()).toEqual(Object.keys(commands.discriminator.mapping).sort());
  });
});
