// @vitest-environment node
import { beforeEach, describe, expect, it, vi } from "vitest";

import { POST } from "./route";

const revalidateTag = vi.hoisted(() => vi.fn());
vi.mock("next/cache", () => ({ revalidateTag }));

const post = (body: string, secret?: string) =>
  POST(
    new Request("http://localhost/api/revalidate", {
      method: "POST",
      body,
      headers: secret === undefined ? {} : { "X-Revalidate-Secret": secret },
    }),
  );

beforeEach(() => {
  revalidateTag.mockReset();
  vi.stubEnv("REVALIDATE_SECRET", "secret");
});

describe("POST /api/revalidate", () => {
  it("expires the tags at once", async () => {
    const response = await post('{"tags":["catalog","content"]}', "secret");
    expect(response.status).toBe(200);
    expect(revalidateTag.mock.calls).toEqual([
      ["catalog", { expire: 0 }],
      ["content", { expire: 0 }],
    ]);
  });

  it.each([undefined, "", "wrong", "secret2"])("rejects the secret %j", async (secret) => {
    expect((await post('{"tags":["catalog"]}', secret)).status).toBe(403);
    expect(revalidateTag).not.toHaveBeenCalled();
  });

  it("is off without a configured secret", async () => {
    vi.stubEnv("REVALIDATE_SECRET", "");
    expect((await post('{"tags":["catalog"]}', "")).status).toBe(403);
  });

  it.each(["", "null", "[]", "{}", '{"tags":"catalog"}', '{"tags":[]}', '{"tags":["x"]}'])(
    "rejects the body %j",
    async (body) => {
      expect((await post(body, "secret")).status).toBe(400);
      expect(revalidateTag).not.toHaveBeenCalled();
    },
  );
});
