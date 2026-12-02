import test from 'node:test';
import assert from 'node:assert/strict';
import {configuration} from './load-config.mjs';
// Synthetic fixture only, never an approved cohort, duration or business rule.
const fixture = () => ({LOAD_ACK:'isolated-synthetic-staging', LOAD_BASE_URL:'https://synthetic.invalid', LOAD_VUS:'2', LOAD_DURATION:'1m', LOAD_TIMEOUT:'2s', LOAD_PAUSE_SECONDS:'0', LOAD_TOKENS_JSON:'["synthetic-a","synthetic-b"]', LOAD_READ_PATHS_JSON:'["/me","/feed"]', LOAD_SESSION_CONFIG_JSON:'{"mode":"practice","format":"objective","question_count":2,"topic":"Synthetic"}', LOAD_RUN_ID:'synthetic-test'});
test('accepts explicit synthetic configuration', () => assert.equal(configuration(fixture()).vus, 2));
test('requires every operational value', () => {for (const key of Object.keys(fixture())) {const env=fixture(); delete env[key]; assert.throws(() => configuration(env));}});
test('rejects unsafe target and missing isolation acknowledgement', () => {for (const value of ['http://synthetic.invalid','https://user:secret@synthetic.invalid','https://synthetic.invalid?token=x']) assert.throws(() => configuration({...fixture(),LOAD_BASE_URL:value})); assert.throws(() => configuration({...fixture(),LOAD_ACK:'production'}));});
test('requires distinct synthetic accounts and enough tokens', () => {for (const tokens of ['[]','["same","same"]','["one"]']) assert.throws(() => configuration({...fixture(), LOAD_TOKENS_JSON:tokens}));});
test('rejects unspecific durations, invalid pacing and unapproved paths', () => {for (const env of [{LOAD_DURATION:'0s'},{LOAD_PAUSE_SECONDS:'-1'},{LOAD_VUS:'1.5'},{LOAD_READ_PATHS_JSON:'["/me/export"]'}]) assert.throws(() => configuration({...fixture(),...env}));});
test('competitive mode needs an explicit clock', () => assert.throws(() => configuration({...fixture(),LOAD_SESSION_CONFIG_JSON:'{"mode":"competitive","format":"objective","question_count":2,"topic":"Synthetic"}'})));
