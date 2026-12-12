/** Error code map (flattened). */

import { $t } from "@/locales";

const errorCode: Record<string, string> = {
  "401": $t("shared.utils.errorCode.unauthorized"),
  "403": $t("shared.utils.errorCode.forbidden"),
  "404": $t("shared.utils.errorCode.notFound"),
  default: $t("shared.utils.errorCode.unknown"),
};

export default errorCode;
