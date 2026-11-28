import { describe, expect, it } from "vitest";
import { ApiError, createApi } from "../api";
import { BASE, fakeApi } from "./fakeApi";

const KEY = "operator-key-0000-not-a-real-secret";

describe("api client", () => {
  it("never sends the operator key on reads", async () => {
    const { requests } = fakeApi({ "GET /runs": [] });
    await createApi(BASE, () => KEY).get("/runs");
    expect(requests[0].headers["Authorization"]).toBeUndefined();
  });

  it("sends the key as a bearer header on writes, and nothing without one", async () => {
    const { requests } = fakeApi({ "POST /runs": { id: "R1" } });
    await createApi(BASE, () => KEY).post("/runs", { seed: 7 });
    await createApi(BASE, () => "").post("/runs", { seed: 7 });
    expect(requests[0].headers["Authorization"]).toBe(`Bearer ${KEY}`);
    expect(requests[0].body).toEqual({ seed: 7 });
    expect(requests[1].headers["Authorization"]).toBeUndefined();
  });

  it("turns an error reply into the server's reason, never echoing the key", async () => {
    fakeApi({
      "POST /versions/V1/publish": { status: 409, body: { detail: "cannot publish version 1: 2 unreviewed case(s): q01, q02" } },
      "POST /datasets": { status: 401, body: { detail: "missing or invalid operator key" } },
    });
    const api = createApi(BASE, () => KEY);
    await expect(api.post("/versions/V1/publish")).rejects.toMatchObject({ status: 409, detail: expect.stringContaining("unreviewed") });
    const unauthorized = await api.post("/datasets").catch((e: ApiError) => e);
    expect((unauthorized as ApiError).detail).toContain("operator key");
    expect(String(unauthorized)).not.toContain(KEY);
  });

  it("explains validation errors field by field", async () => {
    fakeApi({ "POST /runs": { status: 422, body: { detail: [{ loc: ["body", "seed"], msg: "Input should be less than or equal to 2147483647" }] } } });
    await expect(createApi(BASE, () => KEY).post("/runs", {})).rejects.toMatchObject({
      detail: "seed: Input should be less than or equal to 2147483647",
    });
  });
});
