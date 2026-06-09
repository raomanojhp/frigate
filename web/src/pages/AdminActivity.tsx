import { ActivityDistributionGraph } from "@/components/graph/ActivityDistributionGraph";
import ActivityIndicator from "@/components/indicators/activity-indicator";
import {
  Select,
  SelectContent,
  SelectGroup,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import { ToggleGroup, ToggleGroupItem } from "@/components/ui/toggle-group";
import { useAllowedCameras } from "@/hooks/use-allowed-cameras";
import { FrigateConfig } from "@/types/frigateConfig";
import { ReviewDistribution } from "@/types/review";
import { useEffect, useMemo, useState } from "react";
import { isMobile } from "react-device-detect";
import { useTranslation } from "react-i18next";
import useSWR from "swr";

type CameraScope = "mine" | "all";

const WINDOW_OPTIONS: { key: string; seconds: number }[] = [
  { key: "last24Hours", seconds: 24 * 60 * 60 },
  { key: "last7Days", seconds: 7 * 24 * 60 * 60 },
  { key: "last30Days", seconds: 30 * 24 * 60 * 60 },
];

function AdminActivity() {
  const { t } = useTranslation(["views/activity"]);
  const { data: config } = useSWR<FrigateConfig>("config", {
    revalidateOnFocus: false,
  });

  const allowedCameras = useAllowedCameras();

  useEffect(() => {
    document.title = t("documentTitle");
  }, [t]);

  // filters
  const [scope, setScope] = useState<CameraScope>("mine");
  const [camera, setCamera] = useState<string>("all");
  const [windowKey, setWindowKey] = useState<string>("last7Days");

  const timezone = useMemo(
    () =>
      config?.ui.timezone ||
      Intl.DateTimeFormat().resolvedOptions().timeZone ||
      "utc",
    [config?.ui.timezone],
  );

  const { after, before } = useMemo(() => {
    const now = Math.floor(Date.now() / 1000);
    const span =
      WINDOW_OPTIONS.find((option) => option.key === windowKey)?.seconds ??
      7 * 24 * 60 * 60;
    return { after: now - span, before: now };
  }, [windowKey]);

  // The admin endpoint spans every camera; the user-scoped endpoint honors the
  // caller's allowed cameras. The toggle is the only thing that varies between
  // them, mirroring the backend split.
  const endpoint =
    scope === "all" ? "review/distribution/all" : "review/distribution";

  const { data: distribution, isLoading } = useSWR<ReviewDistribution>([
    endpoint,
    {
      cameras: camera,
      after,
      before,
      timezone,
    },
  ]);

  return (
    <div className="flex size-full flex-col p-2">
      <div className="relative flex h-11 w-full items-center justify-between">
        <div className="text-lg font-medium smart-capitalize">{t("title")}</div>
      </div>

      <div className="mt-2 flex flex-wrap items-center gap-3">
        <ToggleGroup
          className="*:rounded-md *:px-3 *:py-2"
          type="single"
          size="sm"
          value={scope}
          onValueChange={(value: CameraScope) => {
            if (value) {
              setScope(value);
            }
          }}
        >
          <ToggleGroupItem value="mine" aria-label={t("scope.mine")}>
            {t("scope.mine")}
          </ToggleGroupItem>
          <ToggleGroupItem value="all" aria-label={t("scope.all")}>
            {t("scope.all")}
          </ToggleGroupItem>
        </ToggleGroup>

        <Select value={camera} onValueChange={setCamera}>
          <SelectTrigger className="w-44">
            <SelectValue placeholder={t("filters.camera")} />
          </SelectTrigger>
          <SelectContent>
            <SelectGroup>
              <SelectItem value="all">{t("filters.allCameras")}</SelectItem>
              {allowedCameras.map((name) => (
                <SelectItem key={name} value={name}>
                  {name.replaceAll("_", " ")}
                </SelectItem>
              ))}
            </SelectGroup>
          </SelectContent>
        </Select>

        <Select value={windowKey} onValueChange={setWindowKey}>
          <SelectTrigger className="w-44">
            <SelectValue placeholder={t("filters.window")} />
          </SelectTrigger>
          <SelectContent>
            <SelectGroup>
              {WINDOW_OPTIONS.map((option) => (
                <SelectItem key={option.key} value={option.key}>
                  {t(`window.${option.key}`)}
                </SelectItem>
              ))}
            </SelectGroup>
          </SelectContent>
        </Select>

        <div className="text-sm text-muted-foreground">
          {t("filters.timezone", { timezone })}
        </div>
      </div>

      <div className="mt-4 flex-1 overflow-y-auto">
        {isLoading || !distribution ? (
          <div className="flex size-full items-center justify-center">
            <ActivityIndicator />
          </div>
        ) : (
          <div className={isMobile ? "w-full" : "max-w-5xl"}>
            <ActivityDistributionGraph
              graphId="activity-distribution"
              distribution={distribution}
            />
          </div>
        )}
      </div>
    </div>
  );
}

export default AdminActivity;
