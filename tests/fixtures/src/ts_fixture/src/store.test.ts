import { makeStore } from "./store";

describe("store", () => {
  it("adds", () => {
    const s = makeStore();
    s.add({ id: "1", label: "a" });
    expect(s).toBeDefined();
  });

  test("finds", async () => {
    expect(await makeStore().find("x")).toBeUndefined();
  });
});
