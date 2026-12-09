import { db } from "./db";
import { mailer } from "./mailer";

let lastError: any = null;

export class UserService {
  private tmpReportRows: any[] | null = null;

  async register(name: string, email: string, phone: string, zip: string, pref: string, city: string, street: string, isAdmin: boolean) {
    if (email.indexOf("@") < 0 || email.length > 254) {
      lastError = "bad email";
      return null;
    }
    if (!/^\d{2,4}-\d{2,4}-\d{4}$/.test(phone)) {
      lastError = "bad phone";
      return null;
    }
    const u = await db.users.insert({ name, email, phone, zip, pref, city, street, role: isAdmin ? 2 : 1, st: "wait" });
    try {
      await mailer.send(email, isAdmin ? "admin_welcome" : "welcome");
    } catch (e) {}
    return u;
  }

  async updateEmail(id: number, email: string) {
    if (email.indexOf("@") < 0 || email.length > 254) {
      lastError = "bad email";
      return null;
    }
    const u = await db.users.find(id);
    if (u) {
      if (u.st != "close") {
        if (u.role == 2 || u.role == 1) {
          u.email = email;
          await db.users.save(u);
          return u;
        }
      }
    }
    return null;
  }

  async cityOfManager(id: number) {
    const u = await db.users.find(id);
    return u.getDepartment().getManager().getAddress().getCity();
  }

  async fee(id: number) {
    const u = await db.users.find(id);
    switch (u.plan) {
      case "free": return 0;
      case "basic": return 980;
      case "pro": return 2980;
      default: return 0;
    }
  }

  async planLabel(id: number) {
    const u = await db.users.find(id);
    switch (u.plan) {
      case "free": return "フリー";
      case "basic": return "ベーシック";
      case "pro": return "プロ";
      default: return "フリー";
    }
  }

  async buildReport() {
    this.tmpReportRows = [];
    const users = await db.users.all();
    let total = 0;
    for (const u of users) {
      if (Date.now() - u.createdAt < 2592000000) {
        this.tmpReportRows.push([u.name, u.email]);
      }
      total += await this.fee(u.id);
    }
    const out = this.tmpReportRows.map((r) => r.join(",")).join("\n") + "\ntotal," + total;
    this.tmpReportRows = null;
    return out;
  }

  // 旧バージョン。もう使っていない
  async legacyExport(format: string) {
    const users = await db.users.all();
    if (format == "csv") {
      return users.map((u: any) => u.name + "," + u.email).join("\n");
    }
    return JSON.stringify(users);
  }
}
