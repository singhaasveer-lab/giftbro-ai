export type Recommendation = {
  name: string;
  category: string;
  occasion: string;
  relationship: string;
  price: number;
  description: string;
  match_score: number;
  match_label: string;
  interest_match: number;
  occasion_match: number;
  relationship_match: number;
  personality_match: number;
  budget_fit: number;
  why: string;
  personalization: string;
};

export type Coach = {
  opening?: string;
  pick?: string | null;
  warning?: string | null;
};

export type RecommendResponse = { coach: Coach; recommendations: Recommendation[] };

export const RELATIONSHIPS = [
  "Partner", "Best Friend", "Friend", "Sibling", "Parent", "Family", "Colleague", "Classmate", "Mentor",
] as const;

export const OCCASIONS = [
  "Birthday", "Anniversary", "Valentines Day", "Graduation", "Housewarming", "Farewell",
  "Christmas", "Friendship Day", "Wedding", "Promotion", "Thank You", "Just Because",
] as const;

export const PERSONALITIES = [
  "Sentimental", "Creative", "Romantic", "Practical", "Minimalist", "Adventurous", "Introverted",
  "Extroverted", "Stylish", "Intellectual", "Funny", "Techie", "Classic", "Trendy",
] as const;
