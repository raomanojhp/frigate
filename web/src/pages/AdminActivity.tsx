import { useEffect, useMemo, useState } from "react";
import useSWR from "swr";
import Chart from "react-apexcharts";
import { useTranslation } from "react-i18next";
import { isMobile } from "react-device-detect";
import { FaVideo } from "react-icons/fa";
import { LuClock } from "react-icons/lu";
import { MdLabel, MdOutlineLocationOn } from "react-icons/md";
import { useTheme } from "@/context/theme-provider";
import { FrigateConfig } from "@/types/frigateConfig";
import { ToggleGroup, ToggleGroupItem } from "@/components/ui/toggle-group";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";
import { Button } from "@/components/ui/button";
import FilterSwitch from "@/components/filter/FilterSwitch";
import ActivityIndicator from "@/components/indicators/activity-indicator";
import { useAllowedCameras } from "@/hooks/use-allowed-cameras";
import { getTranslatedLabel } from "@/utils/i18n";
import { cn } from "@/lib/utils";

const TIME_RANGES = ["day", "week", "month"] as const;
type TimeRange = (typeof TIME_RANGES)[number];

const RANGE_SECONDS: Record<TimeRange, number> = {
  day: 24 * 60 * 60,
  week: 7 * 24 * 60 * 60,
  month: 30 * 24 * 60 * 60,
};

type SeverityCounts = {
  alert: number;
  detection: number;
};

type ReviewDistribution = {
  [hour: string]: SeverityCounts;
};

const HOUR_KEYS = Array.from({ length: 24 }, (_, hour) =>
  hour.toString().padStart(2, "0"),
);

// hex values matching --severity_alert / --severity_detection in the
// default theme; apexcharts needs concrete colors
const ALERT_COLOR = "#991B1B";
const DETECTION_COLOR = "#EA580C";

export default function AdminActivity() {
  const { t } = useTranslation(["views/adminActivity"]);
  const { theme, systemTheme } = useTheme();
  const { data: config } = useSWR<FrigateConfig>("config", {
    revalidateOnFocus: false,
  });
  const allowedCameras = useAllowedCameras();

  useEffect(() => {
    document.title = t("documentTitle");
  }, [t]);

  // filters

  const [scope, setScope] = useState<"mine" | "all">("mine");
  const [selectedCameras, setSelectedCameras] = useState<string[]>([]);
  const [selectedLabels, setSelectedLabels] = useState<string[]>([]);
  const [selectedZones, setSelectedZones] = useState<string[]>([]);
  const [timeRange, setTimeRange] = useState<TimeRange>("week");
  const [timezone, setTimezone] = useState<string>(
    config?.ui?.timezone ??
      Intl.DateTimeFormat().resolvedOptions().timeZone ??
      "utc",
  );

  const allCameraNames = useMemo(
    () => (config ? Object.keys(config.cameras).sort() : []),
    [config],
  );

  const cameraOptions = useMemo(
    () => (scope === "all" ? allCameraNames : allowedCameras),
    [scope, allCameraNames, allowedCameras],
  );

  const labelOptions = useMemo(() => {
    if (!config) {
      return [];
    }

    const labels = new Set<string>();
    Object.values(config.cameras).forEach((cameraConfig) => {
      cameraConfig.objects.track.forEach((label) => labels.add(label));
      if (cameraConfig.audio.enabled_in_config) {
        cameraConfig.audio.listen.forEach((label) => labels.add(label));
      }
    });
    return [...labels].sort();
  }, [config]);

  const zoneOptions = useMemo(() => {
    if (!config) {
      return [];
    }

    const zones = new Set<string>();
    Object.values(config.cameras).forEach((cameraConfig) => {
      Object.keys(cameraConfig.zones ?? {}).forEach((zone) => zones.add(zone));
    });
    return [...zones].sort();
  }, [config]);

  const timezones = useMemo<string[]>(() => {
    // Intl.supportedValuesOf is ES2022; the tsconfig lib is ES2020 so the
    // method is feature-detected through a narrowed cast
    const intl = Intl as typeof Intl & {
      supportedValuesOf?: (key: "timeZone") => string[];
    };
    const supported = intl.supportedValuesOf?.("timeZone");
    if (supported && supported.length > 0) {
      return supported;
    }
    return ["utc"];
  }, []);

  // data

  const queryParams = useMemo(() => {
    const now = Math.floor(Date.now() / 1000);
    return {
      cameras: selectedCameras.length ? selectedCameras.join(",") : "all",
      labels: selectedLabels.length ? selectedLabels.join(",") : "all",
      zones: selectedZones.length ? selectedZones.join(",") : "all",
      after: now - RANGE_SECONDS[timeRange],
      before: now,
      timezone,
    };
  }, [selectedCameras, selectedLabels, selectedZones, timeRange, timezone]);

  const { data: distribution, isLoading } = useSWR<ReviewDistribution>([
    scope === "all" ? "review/distribution/all" : "review/distribution",
    queryParams,
  ]);

  const series = useMemo<ApexAxisChartSeries>(() => {
    return [
      {
        name: t("series.alert"),
        data: HOUR_KEYS.map((hour) => distribution?.[hour]?.alert ?? 0),
      },
      {
        name: t("series.detection"),
        data: HOUR_KEYS.map((hour) => distribution?.[hour]?.detection ?? 0),
      },
    ];
  }, [distribution, t]);

  const hasData = useMemo(
    () =>
      distribution !== undefined &&
      HOUR_KEYS.some(
        (hour) =>
          (distribution[hour]?.alert ?? 0) > 0 ||
          (distribution[hour]?.detection ?? 0) > 0,
      ),
    [distribution],
  );

  const options = useMemo<ApexCharts.ApexOptions>(() => {
    return {
      chart: {
        id: "review-distribution",
        selection: { enabled: false },
        toolbar: { show: false },
        zoom: { enabled: false },
      },
      colors: [ALERT_COLOR, DETECTION_COLOR],
      grid: { show: false },
      legend: {
        show: true,
        labels: { colors: "#6B6B6B" },
      },
      dataLabels: { enabled: false },
      plotOptions: {
        bar: { columnWidth: "70%" },
      },
      states: {
        active: { filter: { type: "none" } },
      },
      tooltip: {
        theme: systemTheme || theme,
      },
      xaxis: {
        categories: HOUR_KEYS,
        title: {
          text: t("hourOfDay"),
          style: { color: "#6B6B6B" },
        },
        labels: {
          rotate: 0,
          style: { colors: "#6B6B6B" },
        },
        axisBorder: { show: false },
        axisTicks: { show: false },
      },
      yaxis: {
        show: true,
        labels: {
          formatter: (val: number) => Math.ceil(val).toString(),
          style: { colors: "#6B6B6B" },
        },
        min: 0,
      },
    };
  }, [systemTheme, theme, t]);

  return (
    <div className="scrollbar-container flex size-full flex-col overflow-y-auto p-2">
      <div className="flex w-full flex-wrap items-center justify-between gap-2">
        <div className="flex flex-col">
          <div className="text-lg font-medium smart-capitalize">
            {t("title")}
          </div>
          <div className="text-sm text-muted-foreground">
            {t("description")}
          </div>
        </div>
        <ToggleGroup
          className="*:rounded-md *:px-3 *:py-4"
          type="single"
          size="sm"
          value={scope}
          onValueChange={(value: "mine" | "all") => {
            if (value) {
              setScope(value);
              setSelectedCameras([]);
            }
          }}
        >
          <ToggleGroupItem
            className={cn(scope == "mine" ? "" : "*:text-muted-foreground")}
            value="mine"
            aria-label={t("scope.mine")}
          >
            {t("scope.mine")}
          </ToggleGroupItem>
          <ToggleGroupItem
            className={cn(scope == "all" ? "" : "*:text-muted-foreground")}
            value="all"
            aria-label={t("scope.all")}
          >
            {t("scope.all")}
          </ToggleGroupItem>
        </ToggleGroup>
      </div>

      <div className="mt-2 flex w-full flex-wrap items-center gap-2">
        <MultiSelectFilterButton
          icon={<FaVideo className="size-4 text-secondary-foreground" />}
          label={t("filter.cameras")}
          allLabel={t("filter.allCameras")}
          options={cameraOptions}
          selected={selectedCameras}
          setSelected={setSelectedCameras}
        />
        <MultiSelectFilterButton
          icon={<MdLabel className="size-4 text-secondary-foreground" />}
          label={t("filter.labels")}
          allLabel={t("filter.allLabels")}
          options={labelOptions}
          selected={selectedLabels}
          setSelected={setSelectedLabels}
          translateOption={getTranslatedLabel}
        />
        <MultiSelectFilterButton
          icon={
            <MdOutlineLocationOn className="size-4 text-secondary-foreground" />
          }
          label={t("filter.zones")}
          allLabel={t("filter.allZones")}
          options={zoneOptions}
          selected={selectedZones}
          setSelected={setSelectedZones}
        />
        <Select
          value={timeRange}
          onValueChange={(value: TimeRange) => setTimeRange(value)}
        >
          <SelectTrigger className="w-44" aria-label={t("range.label")}>
            <LuClock className="mr-2 size-4 text-secondary-foreground" />
            <SelectValue placeholder={t("range.label")} />
          </SelectTrigger>
          <SelectContent>
            {TIME_RANGES.map((range) => (
              <SelectItem key={range} className="cursor-pointer" value={range}>
                {t(`range.${range}`)}
              </SelectItem>
            ))}
          </SelectContent>
        </Select>
        <Select value={timezone} onValueChange={setTimezone}>
          <SelectTrigger
            className={cn("w-64", isMobile && "w-44")}
            aria-label={t("timezone.label")}
          >
            <SelectValue placeholder={t("timezone.label")} />
          </SelectTrigger>
          <SelectContent className="max-h-[50dvh]">
            {timezones.map((zone) => (
              <SelectItem key={zone} className="cursor-pointer" value={zone}>
                {zone}
              </SelectItem>
            ))}
          </SelectContent>
        </Select>
      </div>

      <div className="mt-4 rounded-lg bg-background_alt p-4">
        {isLoading && distribution === undefined ? (
          <ActivityIndicator className="mx-auto my-16" />
        ) : (
          <>
            {!hasData && (
              <div className="mb-2 text-sm text-muted-foreground">
                {t("noData")}
              </div>
            )}
            <Chart type="bar" options={options} series={series} height="320" />
          </>
        )}
      </div>
    </div>
  );
}

type MultiSelectFilterButtonProps = {
  icon: React.ReactNode;
  label: string;
  allLabel: string;
  options: string[];
  selected: string[];
  setSelected: (selected: string[]) => void;
  translateOption?: (option: string) => string;
};

function MultiSelectFilterButton({
  icon,
  label,
  allLabel,
  options,
  selected,
  setSelected,
  translateOption,
}: MultiSelectFilterButtonProps) {
  const buttonText = useMemo(() => {
    if (selected.length == 0) {
      return allLabel;
    }
    return `${label} (${selected.length})`;
  }, [allLabel, label, selected]);

  return (
    <DropdownMenu>
      <DropdownMenuTrigger asChild>
        <Button
          className="flex items-center gap-2 smart-capitalize"
          aria-label={label}
          variant={selected.length == 0 ? "default" : "select"}
          size="sm"
        >
          {icon}
          <div
            className={cn(
              selected.length ? "text-selected-foreground" : "text-primary",
            )}
          >
            {buttonText}
          </div>
        </Button>
      </DropdownMenuTrigger>
      <DropdownMenuContent className="scrollbar-container max-h-[60dvh] overflow-y-auto p-4">
        <div className="flex flex-col gap-2.5">
          <FilterSwitch
            isChecked={selected.length == 0}
            label={allLabel}
            onCheckedChange={(isChecked) => {
              if (isChecked) {
                setSelected([]);
              }
            }}
          />
          {options.map((option) => (
            <FilterSwitch
              key={option}
              isChecked={selected.includes(option)}
              label={translateOption ? translateOption(option) : option}
              onCheckedChange={(isChecked) => {
                if (isChecked) {
                  setSelected([...selected, option]);
                } else {
                  setSelected(selected.filter((item) => item !== option));
                }
              }}
            />
          ))}
        </div>
      </DropdownMenuContent>
    </DropdownMenu>
  );
}
