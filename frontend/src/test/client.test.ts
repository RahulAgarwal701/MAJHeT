import { describe, expect, it } from "vitest";
import { api, ApiError } from "../api/client";
import { mockApi } from "./utils";

describe("api client", () => {
  it("calls the /api prefix and sends JSON", async () => {
    const calls = mockApi({ "POST /auth/login": { id: 1, full_name: "A", email: "a@x.com", created_at: "" } });
    const u = await api.login("a@x.com", "pw");
    expect(u.id).toBe(1);
    expect(calls[0]).toMatchObject({ method: "POST", path: "/auth/login", body: { email: "a@x.com", password: "pw" } });
    expect((fetch as unknown as { mock: { calls: [string][] } }).mock.calls[0][0]).toBe("/api/auth/login");
  });
  it("turns FastAPI errors into readable messages", async () => {
    mockApi({
      "GET /auth/me": () => ({ status: 401, body: { detail: "Please log in" } }),
      "POST /auth/register": () => ({ status: 422, body: { detail: [{ msg: "too short" }, { msg: "bad email" }] } }),
    });
    await expect(api.me()).rejects.toMatchObject({ status: 401, message: "Please log in" });
    const err = await api.register("x", "y", "z").catch((e) => e);
    expect(err).toBeInstanceOf(ApiError);
    expect(err.message).toBe("too short; bad email");
  });
});
