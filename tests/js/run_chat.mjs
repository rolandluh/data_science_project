// Runs a conversation with the chat of the page and prints the answers as JSON (used by tests/test_chat.py).
// Usage: node tests/js/run_chat.mjs case.json      case.json: { places, kreise, standard, explain, talk: ["text", ..], result: as in js/results.js }
import { readFileSync } from "node:fs";
import { createReader } from "../../app/js/understand.js";
import { createConversation } from "../../app/js/conversation.js";
import { findExplanation, simpleAnswer } from "../../app/js/answers.js";
import { answerResults } from "../../app/js/results.js";

const { places, kreise, standard, explain, talk, result, facts, minimum } = JSON.parse(readFileSync(process.argv[2], "utf8"));
const conversation = createConversation(createReader(places, kreise), standard, (text) => simpleAnswer(text, explain, facts), (text, heard) => answerResults(text, heard, result), () => minimum);
let current = null; // the settings of the page
process.stdout.write(JSON.stringify(talk.map((text) => {
  const answer = conversation.say(text, current);
  if (["search", "compare"].includes(answer.type)) current = answer.settings;
  if (answer.type === "other") answer.explanation = findExplanation(text, explain)?.title || null;
  return answer;
})));
