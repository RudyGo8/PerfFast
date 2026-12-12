import { mount } from "@vue/test-utils";
import { describe, expect, it, vi } from "vitest";
import FaCard from "./cards/fa-card/index.vue";
import FaMatrixTable from "./tables/fa-matrix-table/index.vue";

vi.mock("@/components/base/fa-svg-icon/index.vue", () => ({
  default: { name: "FaSvgIcon", template: "<i />" },
}));

describe("shared module UI", () => {
  it("uses shared UI primitives outside the workbench", () => {
    const views = import.meta.glob<string>(["../views/**/*.vue", "!../views/dashboard/home/**"], {
      query: "?raw",
      import: "default",
      eager: true,
    });
    const direct = /<(?:el-?(?:card|table|tooltip|dialog|drawer)|table)(?=[\s/>])/i;
    expect(Object.keys(views).length).toBeGreaterThan(0);
    expect(
      Object.keys(views).filter((path) => direct.test(views[path]!.replace(/<!--[\s\S]*?-->/g, "")))
    ).toEqual([]);
  });

  it("keeps a scrollable card body separate from header and footer actions", () => {
    const card = mount(FaCard, {
      props: { bodyClass: "overflow-auto" },
      slots: { header: "Title", default: "Rows", footer: "Actions" },
    });
    expect(card.get("header").text()).toBe("Title");
    expect(card.get(".overflow-auto").text()).toBe("Rows");
    expect(card.get("footer").text()).toBe("Actions");
  });

  it("keeps merged headers and editable cells in the matrix", () => {
    const table = mount(FaMatrixTable, {
      props: { grid: true },
      slots: {
        default:
          '<thead><tr><th colspan="2">Group</th></tr></thead><tbody><tr><td>Name</td><td><input /></td></tr></tbody>',
      },
    });
    expect(table.get("th").attributes("colspan")).toBe("2");
    expect(table.find("tbody input").exists()).toBe(true);
  });
});
