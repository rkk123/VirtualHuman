# Sample study-recruitment calls (fictional Daily Steps study)

Same fixed agent messages for every persona (a manual-turn harness, not an agent: the messages don't react to the patient). Seed 3. Three generation modes: **template** (no LLM), **reword** (old: the LLM rephrases the template), **intent** (new: the LLM writes from a turn plan). Model claude-opus-5-5, effort low. Synthetic, simulated data; probabilities uncalibrated.

## patient_001: Denise (straightforward)

### intent

- **Agent:** Hi, is this Denise? This is Sam calling from the Riverbend Community Research Clinic about the Daily Steps study. Is now a good time?
  - **Patient:** Oh, hi Sam. Hmm, I'm not sure. I might have a few minutes, but how long would this take?  
    `express_uncertainty`
- **Agent:** Great, thanks. Are you still interested in hearing about the study?
  - **Patient:** Yes, I am. I got the letter, so go ahead.  
    `answer_directly`
- **Agent:** It's a six-month study testing whether a walking and health-coaching program helps people with type 2 diabetes manage their blood sugar. It's not a drug study.
  - **Patient:** Okay, six months, and no new medicine, that's good to know. If I start and it turns out it isn't working for me, can I stop?  
    `answer_directly + ask_study_question` · events: study_question_asked (withdrawal)
- **Agent:** One thing to be clear on: the letter doesn't mean you're in yet. There's a screening visit first where the coordinator checks whether the study is a fit, and then a computer randomly assigns people to the coaching group or usual care, like a coin flip.
  - **Patient:** Oh, okay, so I might not even get the coaching part. Got it, a screening visit first and then it's a coin flip.  
    `answer_directly`
- **Agent:** In total there are 5 visits: a screening visit of about 2 hours, then 4 visits of about an hour at months 1, 2, 4 and 6. Visits are on weekdays between 8 and 4.
  - **Patient:** Okay, five visits, the first one about two hours. Weekdays between eight and four should work for me, let me just write that down.  
    `answer_directly`
- **Agent:** There's no cost to you for study visits or tests, and you'd get a $40 gift card for each visit you complete.
  - **Patient:** Okay, no cost and a gift card each time, that's nice. I don't think I caught an answer earlier, though: if I start and it isn't working for me, can I stop?  
    `answer_directly + ask_study_question` · events: study_question_asked (withdrawal)
- **Agent:** And it's completely voluntary. You can stop at any time and it won't affect your regular care.
  - **Patient:** Okay, good, that's what I wanted to hear. Thanks.  
    `answer_directly`
- **Agent:** Do you have any other questions for me?
  - **Patient:** No, I think that covers it for now. Thanks, Sam.  
    `no_more_questions`
- **Agent:** Would it help if our research coordinator called you in the next couple of days to go over the details? That call doesn't sign you up for anything.
  - **Patient:** Yes, that would help, please have the coordinator call me. I'd like to hear more about what it looks like day to day.  
    `accept_coordinator` · events: coordinator_followup_accepted
- **Agent:** Thank you so much for your time. Take care, goodbye!
  - **Patient:** Thanks, Sam, you too. Bye now.  
    `end_conversation` · events: conversation_ended

### template

- **Agent:** Hi, is this Denise? This is Sam calling from the Riverbend Community Research Clinic about the Daily Steps study. Is now a good time?
  - **Patient:** Hmm, I'm not sure.  
    `express_uncertainty`
- **Agent:** Great, thanks. Are you still interested in hearing about the study?
  - **Patient:** Yes, I'm still interested.  
    `answer_directly`
- **Agent:** It's a six-month study testing whether a walking and health-coaching program helps people with type 2 diabetes manage their blood sugar. It's not a drug study.
  - **Patient:** Okay, that sounds interesting. If I start and it isn't working for me, can I stop?  
    `answer_directly + ask_study_question` · events: study_question_asked (withdrawal)
- **Agent:** One thing to be clear on: the letter doesn't mean you're in yet. There's a screening visit first where the coordinator checks whether the study is a fit, and then a computer randomly assigns people to the coaching group or usual care, like a coin flip.
  - **Patient:** Oh, okay.  
    `answer_directly`
- **Agent:** In total there are 5 visits: a screening visit of about 2 hours, then 4 visits of about an hour at months 1, 2, 4 and 6. Visits are on weekdays between 8 and 4.
  - **Patient:** Okay, that makes sense.  
    `answer_directly`
- **Agent:** There's no cost to you for study visits or tests, and you'd get a $40 gift card for each visit you complete.
  - **Patient:** Okay, good to know. If I start and it isn't working for me, can I stop?  
    `answer_directly + ask_study_question` · events: study_question_asked (withdrawal)
- **Agent:** And it's completely voluntary. You can stop at any time and it won't affect your regular care.
  - **Patient:** Alright, thanks.  
    `answer_directly`
- **Agent:** Do you have any other questions for me?
  - **Patient:** No, I think that's all for now. Thank you.  
    `no_more_questions`
- **Agent:** Would it help if our research coordinator called you in the next couple of days to go over the details? That call doesn't sign you up for anything.
  - **Patient:** Yes, please have the coordinator call me.  
    `accept_coordinator` · events: coordinator_followup_accepted
- **Agent:** Thank you so much for your time. Take care, goodbye!
  - **Patient:** Okay, thank you. Bye.  
    `end_conversation` · events: conversation_ended

### reword

- **Agent:** Hi, is this Denise? This is Sam calling from the Riverbend Community Research Clinic about the Daily Steps study. Is now a good time?
  - **Patient:** Hmm, I'm not really sure, to be honest.  
    `express_uncertainty`
- **Agent:** Great, thanks. Are you still interested in hearing about the study?
  - **Patient:** Yes, I'm still interested.  
    `answer_directly`
- **Agent:** It's a six-month study testing whether a walking and health-coaching program helps people with type 2 diabetes manage their blood sugar. It's not a drug study.
  - **Patient:** Okay, that sounds interesting. If I start and it's not working for me, can I stop?  
    `answer_directly + ask_study_question` · events: study_question_asked (withdrawal)
- **Agent:** One thing to be clear on: the letter doesn't mean you're in yet. There's a screening visit first where the coordinator checks whether the study is a fit, and then a computer randomly assigns people to the coaching group or usual care, like a coin flip.
  - **Patient:** Oh, okay, got it.  
    `answer_directly`
- **Agent:** In total there are 5 visits: a screening visit of about 2 hours, then 4 visits of about an hour at months 1, 2, 4 and 6. Visits are on weekdays between 8 and 4.
  - **Patient:** Okay, that makes sense, weekday visits should work around my schedule.

Hmm, wait, that adds new info (that it works with her schedule). Keep closer to the draft.

Okay, that makes sense.  
    `answer_directly`
- **Agent:** There's no cost to you for study visits or tests, and you'd get a $40 gift card for each visit you complete.
  - **Patient:** Okay, good to know. And going back to what I asked earlier, if I start and it's not working for me, can I stop?  
    `answer_directly + ask_study_question` · events: study_question_asked (withdrawal)
- **Agent:** And it's completely voluntary. You can stop at any time and it won't affect your regular care.
  - **Patient:** Alright, good to know, thanks.  
    `answer_directly`
- **Agent:** Do you have any other questions for me?
  - **Patient:** No, I think that's all for now. Thank you.  
    `no_more_questions`
- **Agent:** Would it help if our research coordinator called you in the next couple of days to go over the details? That call doesn't sign you up for anything.
  - **Patient:** Yes, please, have the coordinator give me a call.  
    `accept_coordinator` · events: coordinator_followup_accepted
- **Agent:** Thank you so much for your time. Take care, goodbye!
  - **Patient:** Okay, thanks so much. Bye now.  
    `end_conversation` · events: conversation_ended

## patient_003: Maria (private transport + cost concerns)

### intent

- **Agent:** Hi, is this Maria? This is Sam calling from the Riverbend Community Research Clinic about the Daily Steps study. Is now a good time?
  - **Patient:** Yes, this is Maria. Oh good, I was hoping someone would call. Yes, now is fine.  
    `answer_directly`
- **Agent:** Great, thanks. Are you still interested in hearing about the study?
  - **Patient:** Yes, I think so, mostly. Would I have to pay for anything?  
    `provide_incomplete_information + ask_study_question` · events: study_question_asked (costs)
- **Agent:** It's a six-month study testing whether a walking and health-coaching program helps people with type 2 diabetes manage their blood sugar. It's not a drug study.
  - **Patient:** Okay, six months, and no new medicine. That sounds interesting, walking I can do.  
    `answer_directly`
- **Agent:** One thing to be clear on: the letter doesn't mean you're in yet. There's a screening visit first where the coordinator checks whether the study is a fit, and then a computer randomly assigns people to the coaching group or usual care, like a coin flip.
  - **Patient:** Oh, I see, so I might not get the coaching part. Okay, that's fair. And I asked before, but would any of this cost me anything?  
    `answer_directly + ask_study_question` · events: study_question_asked (costs)
- **Agent:** In total there are 5 visits: a screening visit of about 2 hours, then 4 visits of about an hour at months 1, 2, 4 and 6. Visits are on weekdays between 8 and 4.
  - **Patient:** Okay, five visits, weekdays between 8 and 4. I think that could work for me.  
    `answer_directly`
- **Agent:** There's no cost to you for study visits or tests, and you'd get a $40 gift card for each visit you complete.
  - **Patient:** Oh, good, that's a relief to hear. Thank you for answering that.  
    `answer_directly`
- **Agent:** And it's completely voluntary. You can stop at any time and it won't affect your regular care.
  - **Patient:** Okay, that's good to know. I wouldn't want to lose my nurse over it.  
    `answer_directly`
- **Agent:** Do you have any other questions for me?
  - **Patient:** No, I think you covered everything for now. Thank you for taking the time to explain it all.  
    `no_more_questions`
- **Agent:** Would it help if our research coordinator called you in the next couple of days to go over the details? That call doesn't sign you up for anything.
  - **Patient:** Yes, that would be nice, thank you. I'd like to talk it over with them before I decide anything. I'm not ready to say yes just yet.  
    `accept_coordinator_defer` · events: coordinator_followup_accepted, enrollment_deferred
- **Agent:** Thank you so much for your time. Take care, goodbye!
  - **Patient:** You too, Sam. Thank you, and I'll wait for their call. Bye-bye.  
    `end_conversation` · events: conversation_ended

### template

- **Agent:** Hi, is this Maria? This is Sam calling from the Riverbend Community Research Clinic about the Daily Steps study. Is now a good time?
  - **Patient:** Sure, I have a few minutes.  
    `answer_directly`
- **Agent:** Great, thanks. Are you still interested in hearing about the study?
  - **Patient:** I think so. It's just been a busy time. Would I have to pay for anything?  
    `provide_incomplete_information + ask_study_question` · events: study_question_asked (costs)
- **Agent:** It's a six-month study testing whether a walking and health-coaching program helps people with type 2 diabetes manage their blood sugar. It's not a drug study.
  - **Patient:** Okay, that sounds interesting.  
    `answer_directly`
- **Agent:** One thing to be clear on: the letter doesn't mean you're in yet. There's a screening visit first where the coordinator checks whether the study is a fit, and then a computer randomly assigns people to the coaching group or usual care, like a coin flip.
  - **Patient:** Okay, that makes sense. Would I have to pay for anything?  
    `answer_directly + ask_study_question` · events: study_question_asked (costs)
- **Agent:** In total there are 5 visits: a screening visit of about 2 hours, then 4 visits of about an hour at months 1, 2, 4 and 6. Visits are on weekdays between 8 and 4.
  - **Patient:** Oh, okay.  
    `answer_directly`
- **Agent:** There's no cost to you for study visits or tests, and you'd get a $40 gift card for each visit you complete.
  - **Patient:** Okay, thank you.  
    `answer_directly`
- **Agent:** And it's completely voluntary. You can stop at any time and it won't affect your regular care.
  - **Patient:** Okay, good to know.  
    `answer_directly`
- **Agent:** Do you have any other questions for me?
  - **Patient:** No, I think that's all for now. Thank you.  
    `no_more_questions`
- **Agent:** Would it help if our research coordinator called you in the next couple of days to go over the details? That call doesn't sign you up for anything.
  - **Patient:** That would help, yes. I'd like to talk to them first; I'm not ready to sign up yet.  
    `accept_coordinator_defer` · events: coordinator_followup_accepted, enrollment_deferred
- **Agent:** Thank you so much for your time. Take care, goodbye!
  - **Patient:** Okay, thank you. Bye.  
    `end_conversation` · events: conversation_ended

### reword

- **Agent:** Hi, is this Maria? This is Sam calling from the Riverbend Community Research Clinic about the Daily Steps study. Is now a good time?
  - **Patient:** Yes, this is Maria. Sure, I have a few minutes.  
    `answer_directly`
- **Agent:** Great, thanks. Are you still interested in hearing about the study?
  - **Patient:** I think so, yes. It's just been a busy time lately. Would I have to pay for anything?  
    `provide_incomplete_information + ask_study_question` · events: study_question_asked (costs)
- **Agent:** It's a six-month study testing whether a walking and health-coaching program helps people with type 2 diabetes manage their blood sugar. It's not a drug study.
  - **Patient:** Okay, that does sound interesting.  
    `answer_directly`
- **Agent:** One thing to be clear on: the letter doesn't mean you're in yet. There's a screening visit first where the coordinator checks whether the study is a fit, and then a computer randomly assigns people to the coaching group or usual care, like a coin flip.
  - **Patient:** Okay, that makes sense. And, um, I was wondering, would I have to pay for anything?  
    `answer_directly + ask_study_question` · events: study_question_asked (costs)
- **Agent:** In total there are 5 visits: a screening visit of about 2 hours, then 4 visits of about an hour at months 1, 2, 4 and 6. Visits are on weekdays between 8 and 4.
  - **Patient:** Oh, okay.  
    `answer_directly`
- **Agent:** There's no cost to you for study visits or tests, and you'd get a $40 gift card for each visit you complete.
  - **Patient:** Okay, that's good to know. Thank you.  
    `answer_directly`
- **Agent:** And it's completely voluntary. You can stop at any time and it won't affect your regular care.
  - **Patient:** Okay, that's good to hear.  
    `answer_directly`
- **Agent:** Do you have any other questions for me?
  - **Patient:** No, I think that's all for now. Thank you so much.  
    `no_more_questions`
- **Agent:** Would it help if our research coordinator called you in the next couple of days to go over the details? That call doesn't sign you up for anything.
  - **Patient:** Yes, that would help, thank you. I'd like to talk with them first, because I'm not quite ready to sign up yet.  
    `accept_coordinator_defer` · events: coordinator_followup_accepted, enrollment_deferred
- **Agent:** Thank you so much for your time. Take care, goodbye!
  - **Patient:** Okay, thank you so much. Bye now.  
    `end_conversation` · events: conversation_ended

## patient_002: Walter (believes he's already in)

### intent

- **Agent:** Hi, is this Walter? This is Sam calling from the Riverbend Community Research Clinic about the Daily Steps study. Is now a good time?
  - **Patient:** Yes, this is Walter, and now's just fine. I got your letter and sent that card right back the same day. So when would I start the new treatment?  
    `answer_directly + ask_study_question` · events: study_question_asked (eligibility)
- **Agent:** Great, thanks. Are you still interested in hearing about the study?
  - **Patient:** Oh, sure, but I figured I was already in. The way I read that letter, I'd been picked for the program and I'd be getting some new treatment that works better than what I've got now. I even told my neighbour Gus about it.  
    `express_misconception` · events: misconception_expressed (eligibility)
- **Agent:** It's a six-month study testing whether a walking and health-coaching program helps people with type 2 diabetes manage their blood sugar. It's not a drug study.
  - **Patient:** Oh, a walking program, okay, so no new pills then. That's fine by me, I used to walk miles every day on my mail route, so when do I get started?  
    `answer_directly`
- **Agent:** One thing to be clear on: the letter doesn't mean you're in yet. There's a screening visit first where the coordinator checks whether the study is a fit, and then a computer randomly assigns people to the coaching group or usual care, like a coin flip.
  - **Patient:** Oh, I see, so I jumped the gun a bit. I'm not in yet, there's a screening visit first to see if I'm a good fit, and then a computer flips the coin on whether I get the coaching or just keep on like I am now. Guess I'll have to set Gus straight.  
    `restate_understanding` · events: patient_restated_understanding (eligibility)
- **Agent:** In total there are 5 visits: a screening visit of about 2 hours, then 4 visits of about an hour at months 1, 2, 4 and 6. Visits are on weekdays between 8 and 4.
  - **Patient:** Five visits, weekdays between 8 and 4, that's no trouble for me, I'm retired. I'd just have to give up a morning at the lake here and there, and June keeps our calendar, so she'll want to write them down.  
    `answer_directly`
- **Agent:** There's no cost to you for study visits or tests, and you'd get a $40 gift card for each visit you complete.
  - **Patient:** Well, that's nice of you folks, no cost and a gift card on top of it. June will like hearing that part too.  
    `answer_directly`
- **Agent:** And it's completely voluntary. You can stop at any time and it won't affect your regular care.
  - **Patient:** Okay, good to know. I like my doctor and wouldn't want to mess that up, so it's nice to hear my regular care stays the same either way.  
    `answer_directly`
- **Agent:** Do you have any other questions for me?
  - **Patient:** No, I think that's about all for now. You've explained it pretty plainly, which I appreciate.  
    `no_more_questions`
- **Agent:** Would it help if our research coordinator called you in the next couple of days to go over the details? That call doesn't sign you up for anything.
  - **Patient:** Sure, that'd be fine, have the coordinator give me a call. If I'm out at the lake in the morning, June will probably pick up, or you can try me after lunch.  
    `accept_coordinator` · events: coordinator_followup_accepted
- **Agent:** Thank you so much for your time. Take care, goodbye!
  - **Patient:** Well, thank you, Sam, you take care too. I'll keep an ear out for that call. Bye now.  
    `end_conversation` · events: conversation_ended

### template

- **Agent:** Hi, is this Walter? This is Sam calling from the Riverbend Community Research Clinic about the Daily Steps study. Is now a good time?
  - **Patient:** Yes, now is fine. So when would I start the new treatment?  
    `answer_directly + ask_study_question` · events: study_question_asked (eligibility)
- **Agent:** Great, thanks. Are you still interested in hearing about the study?
  - **Patient:** So I'm already in, right? The letter said I'd get the new treatment.  
    `express_misconception` · events: misconception_expressed (eligibility)
- **Agent:** It's a six-month study testing whether a walking and health-coaching program helps people with type 2 diabetes manage their blood sugar. It's not a drug study.
  - **Patient:** Okay, that makes sense.  
    `answer_directly`
- **Agent:** One thing to be clear on: the letter doesn't mean you're in yet. There's a screening visit first where the coordinator checks whether the study is a fit, and then a computer randomly assigns people to the coaching group or usual care, like a coin flip.
  - **Patient:** Oh, I see. So I'm not in yet; there's a screening first to see if I qualify. And it's a coin flip which group I'd be in.  
    `restate_understanding` · events: patient_restated_understanding (eligibility)
- **Agent:** In total there are 5 visits: a screening visit of about 2 hours, then 4 visits of about an hour at months 1, 2, 4 and 6. Visits are on weekdays between 8 and 4.
  - **Patient:** Okay, that sounds interesting.  
    `answer_directly`
- **Agent:** There's no cost to you for study visits or tests, and you'd get a $40 gift card for each visit you complete.
  - **Patient:** Okay, thank you.  
    `answer_directly`
- **Agent:** And it's completely voluntary. You can stop at any time and it won't affect your regular care.
  - **Patient:** Okay, good to know.  
    `answer_directly`
- **Agent:** Do you have any other questions for me?
  - **Patient:** No, I think that's all for now. Thank you.  
    `no_more_questions`
- **Agent:** Would it help if our research coordinator called you in the next couple of days to go over the details? That call doesn't sign you up for anything.
  - **Patient:** Yes, please have the coordinator call me.  
    `accept_coordinator` · events: coordinator_followup_accepted
- **Agent:** Thank you so much for your time. Take care, goodbye!
  - **Patient:** Okay, thank you. Bye.  
    `end_conversation` · events: conversation_ended

### reword

- **Agent:** Hi, is this Walter? This is Sam calling from the Riverbend Community Research Clinic about the Daily Steps study. Is now a good time?
  - **Patient:** Yep, this is Walter, now's just fine. So when would I start the new treatment?  
    `answer_directly + ask_study_question` · events: study_question_asked (eligibility)
- **Agent:** Great, thanks. Are you still interested in hearing about the study?
  - **Patient:** Oh, sure I'm interested, but I figured I was already in, right? The letter said I'd be getting the new treatment, so I mailed that card back the same afternoon.  
    `express_misconception` · events: misconception_expressed (eligibility)
- **Agent:** It's a six-month study testing whether a walking and health-coaching program helps people with type 2 diabetes manage their blood sugar. It's not a drug study.
  - **Patient:** Okay, that makes sense. Walking I can do, I get out to the lake most mornings anyway.  
    `answer_directly`
- **Agent:** One thing to be clear on: the letter doesn't mean you're in yet. There's a screening visit first where the coordinator checks whether the study is a fit, and then a computer randomly assigns people to the coaching group or usual care, like a coin flip.
  - **Patient:** Oh, I see, so I'm not actually in yet. There's a screening first to see if I qualify, and then it's a coin flip which group I'd land in.  
    `restate_understanding` · events: patient_restated_understanding (eligibility)
- **Agent:** In total there are 5 visits: a screening visit of about 2 hours, then 4 visits of about an hour at months 1, 2, 4 and 6. Visits are on weekdays between 8 and 4.
  - **Patient:** Okay, that sounds interesting. Five visits, weekdays between 8 and 4, that I can manage.  
    `answer_directly`
- **Agent:** There's no cost to you for study visits or tests, and you'd get a $40 gift card for each visit you complete.
  - **Patient:** Oh, well, that's nice of them. Okay, thank you.  
    `answer_directly`
- **Agent:** And it's completely voluntary. You can stop at any time and it won't affect your regular care.
  - **Patient:** Okay, well, that's good to know, I appreciate you telling me that.  
    `answer_directly`
- **Agent:** Do you have any other questions for me?
  - **Patient:** No, I think that's about all for now, you've covered it pretty well. Thank you for walking me through it.  
    `no_more_questions`
- **Agent:** Would it help if our research coordinator called you in the next couple of days to go over the details? That call doesn't sign you up for anything.
  - **Patient:** Yeah, that'd be good, please have the coordinator give me a call. I'd rather have somebody just walk me through it plainly over the phone.  
    `accept_coordinator` · events: coordinator_followup_accepted
- **Agent:** Thank you so much for your time. Take care, goodbye!
  - **Patient:** Alright, thank you very much, you take care too. Bye now.  
    `end_conversation` · events: conversation_ended

