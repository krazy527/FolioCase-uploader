export type YouTubeVideo = {
  id: string; etag: string; title: string; description: string;
  privacy: string; publishAt: string | null; publishedAt: string;
  thumbnailUrl: string | null; views: string; likes: string; comments: string;
};

export type YouTubeChannel = {
  id: string; title: string; subscribers: string | null; views: string; videos: string;
};

export type AnalyticsDay = {
  date: string; views: number; watchMinutes: number; averageSeconds: number;
  retentionPercent: number; subscribersGained: number; subscribersLost: number;
};

export type YouTubeOverview = {
  channel: YouTubeChannel; videos: YouTubeVideo[]; nextPageToken: string | null;
  analytics: { state: "ok" | "unavailable"; startDate: string; endDate: string; days: AnalyticsDay[]; detail?: string };
  fetchedAt: string;
};
