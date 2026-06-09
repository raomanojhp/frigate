import { useTheme } from "@/context/theme-provider";
import { ReviewDistribution } from "@/types/review";
import { useMemo } from "react";
import Chart from "react-apexcharts";
import { useTranslation } from "react-i18next";

type ActivityDistributionGraphProps = {
  graphId: string;
  distribution: ReviewDistribution;
};

const HOURS = Array.from({ length: 24 }, (_, hour) =>
  hour.toString().padStart(2, "0"),
);

export function ActivityDistributionGraph({
  graphId,
  distribution,
}: ActivityDistributionGraphProps) {
  const { t } = useTranslation(["views/activity"]);
  const { theme, systemTheme } = useTheme();

  const series = useMemo<ApexAxisChartSeries>(
    () => [
      {
        name: t("severity.alert"),
        data: HOURS.map((hour) => distribution[hour]?.alert ?? 0),
      },
      {
        name: t("severity.detection"),
        data: HOURS.map((hour) => distribution[hour]?.detection ?? 0),
      },
    ],
    [distribution, t],
  );

  const options = useMemo(() => {
    return {
      chart: {
        id: graphId,
        toolbar: {
          show: false,
        },
        zoom: {
          enabled: false,
        },
      },
      // alert then detection, matching the rest of the review UI
      colors: ["#FA5252", "#FF9966"],
      grid: {
        show: false,
      },
      legend: {
        show: true,
        position: "top",
        labels: {
          colors: "#6B6B6B",
        },
      },
      dataLabels: {
        enabled: false,
      },
      plotOptions: {
        bar: {
          columnWidth: "70%",
        },
      },
      states: {
        active: {
          filter: {
            type: "none",
          },
        },
      },
      tooltip: {
        theme: systemTheme || theme,
      },
      xaxis: {
        categories: HOURS,
        title: {
          text: t("chart.hourOfDay"),
          style: {
            color: "#6B6B6B",
            fontWeight: 400,
          },
        },
        labels: {
          style: {
            colors: "#6B6B6B",
          },
        },
        axisBorder: {
          show: false,
        },
        axisTicks: {
          show: false,
        },
      },
      yaxis: {
        show: true,
        min: 0,
        forceNiceScale: true,
        labels: {
          formatter: (val: number) => Math.round(val).toString(),
          style: {
            colors: "#6B6B6B",
          },
        },
      },
    } as ApexCharts.ApexOptions;
  }, [graphId, systemTheme, theme, t]);

  return <Chart type="bar" options={options} series={series} height="360" />;
}
