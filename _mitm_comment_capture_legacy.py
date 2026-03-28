# -*- coding: utf-8 -*-
"""
mitmproxy addon:  JS ?
?1.  HTML 
2.  JS  session  API
3. JS  URL itmproxy ?
 API ?HTTPS ?"""

import json
import re
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from mitmproxy import http

OUTPUT_DIR = Path(__file__).parent / "Volume" / "wechat_comments"
LOG_DIR = Path(__file__).parent / "Volume"
LOG_FILE = LOG_DIR / "wechat_comment_capture.log"
CONFIG_PATH = Path(__file__).parent / "pipeline_config.json"
SIGNAL_FILE = Path(__file__).parent / "runtime" / "capture_signal.json"

_last_config_update = 0

# JS  WebView  API ?
INJECT_JS = r"""
(function() {
    'use strict';
    if (window.__comment_injected__) return;
    window.__comment_injected__ = true;

    var diag = {
        topEqWin: false,
        winBridgeExists: false,
        bridgeHooked: false,
        hookMethod: '',
        jsonParseHooked: false,
        patchAttempts: []
    };

    function log(msg) { try { console.log('[CC] ' + msg); } catch(e) {} }

    var OrigXHR = XMLHttpRequest;
    function sendData(data, source) {
        try {
            var payload = JSON.stringify({
                article_url: location.href,
                capture_source: source,
                raw_data: data
            });
            var xhr = new OrigXHR();
            xhr.open('POST', '/mp/__comment_exfil__', true);
            xhr.setRequestHeader('Content-Type', 'application/json');
            xhr.send(payload);
            new Image().src = '/mp/__comment_signal__?n=' + encodeURIComponent(
                (data.elected_comment || []).length
            ) + '&s=' + source + '&t=' + Date.now();
            log('sent ' + payload.length + ' bytes via ' + source);
        } catch(e) { log('sendData err: ' + e.message); }
    }

    function sendSignal(params) {
        var qs = '';
        for (var k in params) {
            qs += '&' + k + '=' + encodeURIComponent(params[k]);
        }
        new Image().src = '/mp/__comment_signal__?t=' + Date.now() + qs;
    }

    sendSignal({status: 'js_loaded'});

    // =========================================================
    // 文章信息提取
    // =========================================================
    function extractArticleInfo() {
        var info = {};
        try {
            // 标题
            info.title = document.title || '';
            var h1 = document.querySelector('#activity-name, .rich_media_title');
            if (h1) info.title = h1.innerText.trim();

            // 公众号名称
            var acctEl = document.querySelector('#js_name, .account_nickname_inner, .wx_follow_nickname');
            info.account_name = acctEl ? acctEl.innerText.trim() : '';

            // 作者
            var authorEl = document.querySelector('#js_author_name, .rich_media_meta_text');
            info.author = authorEl ? authorEl.innerText.trim() : '';

            // 发布时间
            var timeEl = document.querySelector('#publish_time, #post-date, .rich_media_meta_text[id*="time"]');
            info.publish_time = timeEl ? timeEl.innerText.trim() : '';

            // 正文 HTML + 纯文本
            var contentEl = document.querySelector('#js_content, .rich_media_content');
            if (contentEl) {
                info.content_html = contentEl.innerHTML;
                info.content_text = contentEl.innerText.trim();
            } else {
                info.content_html = '';
                info.content_text = '';
            }

            // 封面图
            var coverEl = document.querySelector('meta[property="og:image"]');
            info.cover_image = coverEl ? coverEl.getAttribute('content') : '';

            // 摘要
            var descEl = document.querySelector('meta[name="description"], meta[property="og:description"]');
            info.description = descEl ? descEl.getAttribute('content') : '';

            // 阅读数 / 点赞数 / 在看数
            var readEl = document.querySelector('#js_read_num, .read_num');
            info.read_num = readEl ? readEl.innerText.trim() : '';
            var likeEl = document.querySelector('#js_like_num, .like_num_pc');
            info.like_num = likeEl ? likeEl.innerText.trim() : '';
            var watchEl = document.querySelector('#js_watch_num, .watch_num_pc');
            info.watch_num = watchEl ? watchEl.innerText.trim() : '';

            // biz / mid / idx（从 URL 或 window.source）
            info.article_url = location.href;
            try {
                var src = window.source || {};
                info.biz = src.__biz || '';
                info.mid = src.mid || '';
                info.idx = src.idx || '';
            } catch(e) {}
            if (!info.biz) {
                var m = location.href.match(/__biz=([^&]+)/);
                if (m) info.biz = decodeURIComponent(m[1]);
            }
        } catch(e) {
            info._extract_err = e.message;
        }
        return info;
    }

    function sendArticleInfo() {
        try {
            var info = extractArticleInfo();
            var payload = JSON.stringify({
                article_url: location.href,
                capture_source: 'article_info',
                raw_data: info
            });
            var xhr = new OrigXHR();
            xhr.open('POST', '/mp/__article_exfil__', true);
            xhr.setRequestHeader('Content-Type', 'application/json');
            xhr.send(payload);
            log('article info sent: ' + info.title);
        } catch(e) {
            log('sendArticleInfo err: ' + e.message);
        }
    }

    // 页面加载完成后提取文章信息
    if (document.readyState === 'complete' || document.readyState === 'interactive') {
        setTimeout(sendArticleInfo, 1500);
    } else {
        document.addEventListener('DOMContentLoaded', function() {
            setTimeout(sendArticleInfo, 1500);
        });
    }

    function hasCommentData(obj) {
        return obj && (obj.elected_comment ||
            typeof obj.elected_comment_total_cnt !== 'undefined');
    }

    // =========================================================
    // 自动翻页：收集所有评论批次，自动请求下一页
    // =========================================================
    var allComments = [];
    var totalCnt = 0;
    var lastBuffer = '';
    var currentOffset = 0;
    var autoPageTimer = null;
    var paginationDone = false;

    // 发送最终合并数据（包含补全后的楼中楼）
    function sendFinalMerged() {
        var merged = {
            elected_comment: allComments,
            elected_comment_total_cnt: totalCnt,
            _merged: true,
            _pages: Math.ceil(allComments.length / 100)
        };
        sendData(merged, 'merged_all');
        sendSignal({
            status: 'all_done',
            collected: String(allComments.length),
            total: String(totalCnt)
        });
    }

    function onCommentBatch(obj) {
        var comments = obj.elected_comment || [];
        var cnt = obj.elected_comment_total_cnt || 0;
        var buf = obj.buffer || '';
        var contFlag = obj.continue_flag;

        if (cnt > totalCnt) totalCnt = cnt;

        // 去重：按 content_id
        var existingIds = {};
        for (var i = 0; i < allComments.length; i++) {
            existingIds[allComments[i].content_id] = true;
        }
        var newCount = 0;
        for (var j = 0; j < comments.length; j++) {
            if (!existingIds[comments[j].content_id]) {
                allComments.push(comments[j]);
                newCount++;
            }
        }

        log('batch: +' + newCount + ' new, total collected=' + allComments.length +
            '/' + totalCnt + ' continue=' + contFlag + ' buf=' + (buf ? buf.substring(0,10) : 'none'));
        sendSignal({
            status: 'batch',
            collected: String(allComments.length),
            total: String(totalCnt),
            newInBatch: String(newCount),
            cont: contFlag ? '1' : '0'
        });

        // 发送当前批次
        sendData(obj, 'json_parse');

        // 如果还有更多，自动请求下一页
        if (contFlag && buf && allComments.length < totalCnt && !paginationDone) {
            lastBuffer = buf;
            currentOffset = allComments.length;
            if (autoPageTimer) clearTimeout(autoPageTimer);
            autoPageTimer = setTimeout(function() {
                fetchNextPage(lastBuffer, currentOffset);
            }, 1500);
        } else if (!contFlag || allComments.length >= totalCnt) {
            paginationDone = true;
            log('ALL DONE top-level: collected ' + allComments.length + '/' + totalCnt);
            // 顶级评论完成后，开始补抓楼中楼
            fetchAllReplies();
        }
    }

    // =========================================================
    // 楼中楼补抓：找出楼中楼不完整的评论，逐一触发 showMoreReplies
    // =========================================================
    // 按 content_id 索引，方便楼中楼回来后更新对应评论
    var commentByCid = {};

    function buildCommentIndex() {
        commentByCid = {};
        for (var i = 0; i < allComments.length; i++) {
            commentByCid[String(allComments[i].content_id)] = allComments[i];
        }
    }

    function fetchAllReplies() {
        buildCommentIndex();
        var needMore = [];
        for (var i = 0; i < allComments.length; i++) {
            var c = allComments[i];
            var rn = c.reply_new || {};
            var fetchedLen = (rn.reply_list || []).length;
            if ((rn.reply_total_cnt || 0) > fetchedLen) {
                needMore.push(c);
            }
        }
        log('楼中楼需补抓: ' + needMore.length + ' 条评论');
        sendSignal({status: 'reply_fetch_start', count: String(needMore.length)});
        if (needMore.length === 0) {
            sendFinalMerged();
            return;
        }
        fetchReplyQueue(needMore, 0);
    }

    // 记录每条评论最新的 continue_flag（由 onReplyBatch 更新）
    var _lastReplyContinue = false;
    var _replyBatchSeen = false;
    var _replyBatchMeta = {count: 0, cont: false};

    function fetchReplyQueue(queue, idx, retryCount) {
        if (idx >= queue.length) {
            log('¥��¥ȫ���������');
            sendSignal({status: 'reply_fetch_done'});
            sendFinalMerged();
            return;
        }
        var c = queue[idx];
        var retry = retryCount || 0;
        var MAX_RETRY = 3; // ͬһ��������� 3 ��
        var cid = String(c.content_id);
        var rn = c.reply_new || {};
        var fetchedLen = (rn.reply_list || []).length;
        var targetLen = rn.reply_total_cnt || 0;
        _lastReplyContinue = false;
        _replyBatchSeen = false;
        _replyBatchMeta = {count: 0, cont: false};
        log('¥��¥����: idx=' + idx + '/' + queue.length + ' cid=' + cid + ' fetched=' + fetchedLen + '/' + targetLen + ' retry=' + retry);
        sendSignal({status: 'reply_progress', idx: String(idx + 1), total: String(queue.length), cid: cid.substring(0,16), fetched: String(fetchedLen), target: String(targetLen), retry: String(retry)});
        triggerShowMoreReplies(c, function() {
            setTimeout(function() {
                if (!_replyBatchSeen) {
                    log('¥��¥�ȴ���ʱ��δ�յ� reply payload cid=' + cid + ' retry=' + retry + ' fetched=' + fetchedLen + '/' + targetLen);
                    sendSignal({status: 'reply_wait_timeout', cid: cid.substring(0,16), retry: String(retry), fetched: String(fetchedLen), target: String(targetLen)});
                } else {
                    log('¥��¥�ȴ���� cid=' + cid + ' batch=' + _replyBatchMeta.count + ' cont=' + (_replyBatchMeta.cont ? '1' : '0') + ' retry=' + retry);
                }

                if (_lastReplyContinue) {
                    if (retry >= MAX_RETRY) {
                        // �����������ޣ�ǿ��������һ��
                        log('¥��¥���Գ��ޣ����� cid=' + cid);
                        sendSignal({status: 'reply_skip', cid: cid.substring(0,16), retry: String(retry)});
                        fetchReplyQueue(queue, idx + 1, 0);
                    } else {
                        log('¥��¥������ҳ cid=' + cid + ' retry=' + retry);
                        fetchReplyQueue(queue, idx, retry + 1);
                    }
                } else {
                    fetchReplyQueue(queue, idx + 1, 0);
                }
            }, 10000);
        });
    }
    var _vmDiagDone = false;
    function diagVmsWithShowMoreReplies() {
        if (_vmDiagDone) return;
        _vmDiagDone = true;
        try {
            var els = document.querySelectorAll('*');
            var found = [];
            for (var i = 0; i < els.length; i++) {
                var vm = els[i].__vue__;
                if (!vm || typeof vm.showMoreReplies !== 'function') continue;
                // 深入展开 cgiData 和 $data
                var info = {};
                for (var k in vm) {
                    if (k[0] === '_' || k[0] === '$') continue;
                    var v = vm[k];
                    if (typeof v === 'function') continue;
                    if (typeof v === 'object' && v !== null) {
                        // 展开对象的第一层
                        var sub = {};
                        for (var sk in v) {
                            if (sk[0] === '_' || sk[0] === '$') continue;
                            sub[sk] = typeof v[sk] === 'object' ? '[obj]' : String(v[sk]).substring(0,30);
                        }
                        info[k] = sub;
                    } else {
                        info[k] = String(v).substring(0, 60);
                    }
                }
                found.push(info);
                if (found.length >= 2) break;
            }
            sendSignal({status: 'vm_diag', count: String(found.length),
                vm0: found[0] ? JSON.stringify(found[0]).substring(0, 500) : 'none',
                vm1: found[1] ? JSON.stringify(found[1]).substring(0, 500) : 'none'});
        } catch(e) {
            sendSignal({status: 'vm_diag', count: 'err', vm0: e.message});
        }
    }

    // 缓存 vm0（列表组件，持有 showMoreReplies 和 list）
    var _listVm = null;
    function getListVm() {
        if (_listVm && typeof _listVm.showMoreReplies === 'function') return _listVm;
        var els = document.querySelectorAll('*');
        for (var i = 0; i < els.length; i++) {
            var vm = els[i].__vue__;
            if (vm && typeof vm.showMoreReplies === 'function' && vm.list) {
                _listVm = vm;
                return vm;
            }
        }
        return null;
    }

    function triggerShowMoreReplies(comment, cb) {
        var cid = String(comment.content_id);
        var found = false;
        // 第一次触发时先做诊断
        diagVmsWithShowMoreReplies();
        try {
            // 找到列表 vm，从其 list 中找匹配的评论对象，传给 showMoreReplies
            var lvm = getListVm();
            if (lvm && lvm.list) {
                var list = lvm.list;
                for (var i = 0; i < list.length; i++) {
                    var item = list[i];
                    if (!item) continue;
                    var itemCid = String(item.content_id || '');
                    if (itemCid === cid) {
                        lvm.showMoreReplies(item);
                        found = true;
                        sendSignal({status: 'reply_trigger', method: 'vue_list', cid: cid.substring(0,16)});
                        log('触发楼中楼 vue_list cid=' + cid);
                        if (cb) setTimeout(cb, 900);
                        return;
                    }
                }
                // list 里没找到（可能该评论不在当前渲染范围）
                sendSignal({status: 'reply_trigger', method: 'not_in_list',
                    cid: cid.substring(0,16), listLen: String(list.length)});
            } else {
                sendSignal({status: 'reply_trigger', method: 'no_list_vm', cid: cid.substring(0,16)});
            }
        } catch(e) {
            log('triggerShowMoreReplies err: ' + e.message);
            sendSignal({status: 'reply_trigger', method: 'err_' + e.message.substring(0,20), cid: cid.substring(0,16)});
            if (cb) cb();
            return;
        }
        // 找不到 Vue vm，尝试点击 DOM 按钮（查找包含 content_id 的祖先元素下的按钮）
        try {
            var cidEls = document.querySelectorAll('[data-content-id="' + cid + '"]');
            for (var j = 0; j < cidEls.length; j++) {
                var btns = cidEls[j].querySelectorAll('[class*="more_reply"], [class*="more-reply"], [class*="viewmore"]');
                if (btns.length > 0) {
                    btns[0].click();
                    found = true;
                    sendSignal({status: 'reply_trigger', method: 'click', cid: cid.substring(0,16)});
                    if (cb) setTimeout(cb, 900);
                    return;
                }
            }
        } catch(e) {}
        // 跳过
        sendSignal({status: 'reply_trigger', method: 'skip', cid: cid.substring(0,16)});
        if (cb) cb();
    }

    // 楼中楼数据识别
    function hasReplyData(obj) {
        return obj && obj.reply_list && typeof obj.reply_list === 'object' &&
            (Array.isArray(obj.reply_list.reply_list) ||
             obj.reply_list.max_reply_id !== undefined);
    }

    // 楼中楼数据回来时，更新 continue 标志，供翻页循环使用
    function onReplyBatch(resp) {
        var rl = resp.reply_list || {};
        var list = rl.reply_list || [];
        var contFlag = !!resp.continue_flag;
        var maxReplyId = rl.max_reply_id || '';
        _lastReplyContinue = contFlag;
        _replyBatchSeen = true;
        _replyBatchMeta = {count: list.length, cont: contFlag};
        log('¥��¥����: ' + list.length + ' �� continue=' + contFlag + ' max_reply_id=' + maxReplyId);
        sendSignal({status: 'reply_batch', count: String(list.length), cont: contFlag ? '1' : '0', maxReplyId: String(maxReplyId).substring(0,16)});
        sendData(resp, 'reply_batch');
    }

    function fetchNextPage(buffer, offset) {
        sendSignal({status: 'fetching_page', offset: String(offset), method: 'pending'});
        setTimeout(function() {
            _doFetchNextPage(buffer, offset);
        }, 800);
    }

    function _doFetchNextPage(buffer, offset) {
        // 方法 1：找 Vue 实例直接调 getCommentData
        // 先不检查 vm.commentId，只要有 getCommentData 就试
        var vueFound = false;
        var vueKeys = [];
        try {
            var allEls = document.querySelectorAll('*');
            for (var i = 0; i < allEls.length; i++) {
                var vm = allEls[i].__vue__;
                if (!vm) continue;
                if (typeof vm.getCommentData === 'function') {
                    vueFound = true;
                    // 记录 vm 的有用属性，方便调试
                    var vmInfo = [];
                    ['commentId','comment_id','id','biz','offset','continueFlag',
                     'continue_flag','buffer','loaded','loading','isLoading'].forEach(function(k) {
                        if (k in vm) vmInfo.push(k + '=' + vm[k]);
                    });
                    log('vue vm found: ' + vmInfo.join(','));
                    sendSignal({status: 'fetching_page', offset: String(offset),
                        method: 'vue_found', vmInfo: vmInfo.join('|')});
                    // 如果 vm 有 offset 属性，说明它自己管理分页状态，直接调用即可
                    vm.getCommentData();
                    break;
                }
                // 记录有哪些 vue 实例
                if (vueKeys.length < 5) {
                    var mts = [];
                    for (var k in vm) {
                        if (typeof vm[k] === 'function') mts.push(k);
                    }
                    vueKeys.push('[' + mts.slice(0,8).join(',') + ']');
                }
            }
            if (!vueFound) {
                sendSignal({status: 'fetching_page', offset: String(offset),
                    method: 'no_vue', vmSample: vueKeys.slice(0,3).join('|')});
            }
        } catch(e) {
            log('vue err: ' + e.message);
            sendSignal({status: 'page_err', detail: 'vue_err_' + e.message});
        }

        // 方法 2：无论 Vue 有没有找到，都触发滚动（双保险）
        try {
            var h = document.body.scrollHeight;
            // 先滚到底，然后多次触发 scroll 事件
            window.scrollTo(0, h);
            var scrollCount = 0;
            var scrollTimer = setInterval(function() {
                window.scrollTo(0, document.body.scrollHeight);
                window.dispatchEvent(new Event('scroll', {bubbles: true}));
                if (++scrollCount >= 5) clearInterval(scrollTimer);
            }, 300);

            // 尝试找 loading 元素并 scrollIntoView
            var loadEl = document.querySelector('.weui-loadmore') ||
                         document.querySelector('.discuss_container_loading') ||
                         document.querySelector('[class*="loadmore"]') ||
                         document.querySelector('[class*="loading"]');
            if (loadEl) {
                loadEl.scrollIntoView({behavior: 'instant', block: 'end'});
                sendSignal({status: 'fetching_page', offset: String(offset),
                    method: 'scroll_with_loadel',
                    elClass: loadEl.className || loadEl.tagName});
            } else {
                sendSignal({status: 'fetching_page', offset: String(offset),
                    method: 'scroll_bottom', bodyH: String(h)});
            }
        } catch(e) {
            sendSignal({status: 'page_err', detail: 'scroll2_err_' + e.message});
        }
    }

    // 防止重复发送同一份数据
    var sentHashes = {};
    function dataHash(obj) {
        var c = obj.elected_comment;
        if (c && c.length > 0) {
            return 'ec_' + c.length + '_' + (c[0].content_id || c[0].nick_name || '');
        }
        return 'cnt_' + (obj.elected_comment_total_cnt || 0);
    }

    function tryExtract(ret, tag) {
        if (!ret) return;
        var obj = ret;
        if (typeof ret === 'string') {
            try { obj = JSON.parse(ret); } catch(e) { return; }
        }
        if (hasCommentData(obj)) {
            var h = dataHash(obj);
            if (!sentHashes[h]) {
                sentHashes[h] = true;
                log('found comment data in ' + tag);
                if (!obj._merged) {
                    onCommentBatch(obj);
                }
            }
            return;
        }
        // 检测楼中楼响应
        if (hasReplyData(obj)) {
            var rh = 'reply_' + JSON.stringify(obj.reply_list).length;
            if (!sentHashes[rh]) {
                sentHashes[rh] = true;
                onReplyBatch(obj);
            }
            return;
        }
        var candidates = [
            obj.resp_json, obj.resp_data, obj.data,
            obj.result,
            obj.jsapi_resp && obj.jsapi_resp.resp_json
        ];
        for (var i = 0; i < candidates.length; i++) {
            var inner = candidates[i];
            if (!inner) continue;
            if (typeof inner === 'string') {
                try { inner = JSON.parse(inner); } catch(e) { continue; }
            }
            if (hasCommentData(inner)) {
                var h2 = dataHash(inner);
                if (!sentHashes[h2]) {
                    sentHashes[h2] = true;
                    log('found comment data in ' + tag + '.inner[' + i + ']');
                    if (!inner._merged) {
                        onCommentBatch(inner);
                    }
                }
                return;
            }
            if (hasReplyData(inner)) {
                var rh2 = 'reply_' + JSON.stringify(inner.reply_list).length;
                if (!sentHashes[rh2]) {
                    sentHashes[rh2] = true;
                    onReplyBatch(inner);
                }
                return;
            }
        }
    }

    // =========================================================
    // 策略 1: Hook WeixinJSBridge.invoke
    // =========================================================
    function patchBridge(bridge, label) {
        if (!bridge || !bridge.invoke || bridge.__cc_hooked__) return false;
        var origInvoke = bridge.invoke;
        bridge.__cc_orig_invoke__ = origInvoke;
        bridge.invoke = function(method, args, callback) {
            if (method === 'H5ExtTransfer' || method === 'webTransfer') {
                var wrappedCb = function() {
                    var rets = Array.prototype.slice.call(arguments);
                    for (var i = 0; i < rets.length; i++) {
                        tryExtract(rets[i], 'bridge_' + method);
                    }
                    if (callback) callback.apply(this, rets);
                };
                return origInvoke.call(bridge, method, args, wrappedCb);
            }
            return origInvoke.call(bridge, method, args, callback);
        };
        bridge.__cc_hooked__ = true;
        diag.bridgeHooked = true;
        diag.hookMethod = label;
        diag.patchAttempts.push(label + ':ok');
        log('bridge hooked OK via ' + label);
        return true;
    }

    function tryPatchAll(reason) {
        var targets = [];
        try { targets.push({w: window, name: 'window'}); } catch(e) {}
        try {
            if (top && top.window) {
                diag.topEqWin = (top.window === window);
                if (top.window !== window) {
                    targets.push({w: top.window, name: 'top'});
                }
            }
        } catch(e) {}

        for (var i = 0; i < targets.length; i++) {
            var t = targets[i];
            try {
                if (t.w.WeixinJSBridge) {
                    patchBridge(t.w.WeixinJSBridge, reason + '_' + t.name);
                }
            } catch(e) {
                diag.patchAttempts.push(reason + '_' + t.name + ':err=' + e.message);
            }
        }
    }

    tryPatchAll('immediate');

    function setupDefineProperty(w, label) {
        try {
            var _b = w.WeixinJSBridge;
            if (_b) patchBridge(_b, 'defprop_existing_' + label);
            Object.defineProperty(w, 'WeixinJSBridge', {
                configurable: true,
                enumerable: true,
                get: function() { return _b; },
                set: function(v) {
                    _b = v;
                    if (v) patchBridge(v, 'defprop_set_' + label);
                }
            });
            diag.patchAttempts.push('defprop_' + label + ':ok');
        } catch(e) {
            diag.patchAttempts.push('defprop_' + label + ':err=' + e.message);
        }
    }

    setupDefineProperty(window, 'win');
    try {
        if (top && top.window && top.window !== window) {
            setupDefineProperty(top.window, 'top');
        }
    } catch(e) {}

    var pollTries = 0;
    var pollTimer = setInterval(function() {
        if (!diag.bridgeHooked) {
            tryPatchAll('poll_' + pollTries);
        } else {
            clearInterval(pollTimer);
        }
        if (++pollTries > 300) clearInterval(pollTimer);
    }, 200);

    document.addEventListener('WeixinJSBridgeReady', function() {
        tryPatchAll('event');
    }, false);

    // =========================================================
    // 策略 2: Hook JSON.parse 拦截评论数据
    // =========================================================
    try {
        var origJSONParse = JSON.parse;
        JSON.parse = function(text) {
            var result = origJSONParse.apply(this, arguments);
            if (result && typeof text === 'string' && text.length > 100) {
                if (text.indexOf('elected_comment') !== -1 ||
                    text.indexOf('reply_list') !== -1) {
                    tryExtract(result, 'json_parse');
                }
            }
            return result;
        };
        JSON.parse.original = origJSONParse;
        diag.jsonParseHooked = true;
    } catch(e) {
        diag.patchAttempts.push('json_parse:err=' + e.message);
    }

    // =========================================================
    // 策略 3: Hook XMLHttpRequest（备用）
    // =========================================================
    var origOpen = OrigXHR.prototype.open;
    OrigXHR.prototype.open = function(m, url) {
        this.__url = url;
        return origOpen.apply(this, arguments);
    };
    var origSend = OrigXHR.prototype.send;
    OrigXHR.prototype.send = function() {
        var self = this;
        if (self.__url && typeof self.__url === 'string' &&
            self.__url.indexOf('appmsg_comment') !== -1 &&
            self.__url.indexOf('__comment_exfil__') === -1) {
            self.addEventListener('load', function() {
                tryExtract(self.responseText, 'xhr');
            });
        }
        return origSend.apply(this, arguments);
    };

    // =========================================================
    // 诊断报告（3 秒后发送）
    // =========================================================
    setTimeout(function() {
        diag.winBridgeExists = !!window.WeixinJSBridge;
        try {
            diag.topEqWin = (top.window === window);
        } catch(e) {}
        diag.bridgeHooked = !!(
            (window.WeixinJSBridge && window.WeixinJSBridge.__cc_hooked__) ||
            (top && top.window && top.window.WeixinJSBridge && top.window.WeixinJSBridge.__cc_hooked__)
        );
        sendSignal({
            status: 'diagnostic',
            topEqWin: diag.topEqWin ? '1' : '0',
            winBridge: diag.winBridgeExists ? '1' : '0',
            hooked: diag.bridgeHooked ? '1' : '0',
            method: diag.hookMethod || 'none',
            jsonHooked: diag.jsonParseHooked ? '1' : '0',
            attempts: diag.patchAttempts.join(',')
        });
    }, 3000);

    log('hooks installed, auto-pagination enabled');
})();
"""


def _log(msg: str) -> None:
    ts = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    line = f"[{ts}] [capture] {msg}"
    print(line, flush=True)
    try:
        LOG_DIR.mkdir(exist_ok=True)
        with LOG_FILE.open("a", encoding="utf-8") as f:
            f.write(line + "\n")
    except Exception:
        pass


def _write_capture_signal(status: str, **fields) -> None:
    """Persist lightweight capture progress for external watchers."""
    try:
        SIGNAL_FILE.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "status": status,
            "timestamp": time.time(),
        }
        payload.update(fields)
        SIGNAL_FILE.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    except Exception as e:
        _log(f"signal write error: {e}")


def _fmt_ts(ts: int) -> str:
    try:
        return datetime.fromtimestamp(ts).strftime("%Y-%m-%d %H:%M")
    except Exception:
        return ""


def _get_location(ip_wording) -> str:
    if not ip_wording:
        return ""
    return ip_wording.get("province_name") or ip_wording.get("country_name") or ""


def _generate_excel(json_path: Path, output_path: Path) -> tuple[bool, str | None]:
    """Use system Python (with openpyxl) to generate Excel."""
    gen_script = SCRIPT_DIR / "_gen_excel.py"
    import shutil
    system_python = (
        r"C:\Users\steseven\AppData\Local\Programs\Python\Python312\python.exe"
        if Path(r"C:\Users\steseven\AppData\Local\Programs\Python\Python312\python.exe").exists()
        else shutil.which("python") or shutil.which("python3") or sys.executable
    )
    try:
        result = subprocess.run(
            [system_python, str(gen_script), str(json_path), str(output_path)],
            capture_output=True, timeout=30
        )
        if result.returncode == 0:
            out = result.stdout.decode("utf-8", errors="replace").strip()
            _log(f"Excel saved: {Path(out).name if out else output_path.name}")
            return True, None
        err = result.stderr.decode("utf-8", errors="replace").strip()[:200] or "unknown excel error"
        _log(f"Excel error: {err}")
        return False, err
    except Exception as e:
        _log(f"Excel error: {e}")
        return False, str(e)


def _save_comments(comment_id: str, data: dict, source_url: str, source: str = "api") -> Path | None:
    """Persist captured comments and return the JSON path on success."""
    try:
        OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
        ts = datetime.now().strftime("%Y%m%d_%H%M%S")
        filename = f"comments_{comment_id}_{ts}.json"
        output = {
            "comment_id": comment_id,
            "capture_time": datetime.now().isoformat(),
            "source_url": source_url,
            "capture_source": source,
            "api_response": data,
        }
        json_path = OUTPUT_DIR / filename
        json_path.write_text(json.dumps(output, ensure_ascii=False, indent=2), "utf-8")

        comments = data.get("elected_comment", [])
        total = data.get("elected_comment_total_cnt", 0)
        reply_batches = data.get("_reply_batches") or []
        nested_replies = sum(
            len((c.get("reply_new") or {}).get("reply_list") or [])
            for c in comments
            if isinstance(c, dict)
        )
        excel_file = None
        excel_error = None
        _log(f"?{len(comments)} ?( {total}) ?{filename}")

        for c in comments[:5]:
            nick = c.get("nick_name", "")
            content = c.get("content", "")[:60]
            likes = c.get("like_num", 0)
            _log(f"  {nick} ({likes}?: {content}")
        if len(comments) > 5:
            _log(f"  ... ?{len(comments)} ?")

        if comments:
            excel_path = OUTPUT_DIR / filename.replace(".json", ".xlsx")
            _write_capture_signal(
                "capturing",
                phase="generating_excel",
                article="",
                count=len(comments) + nested_replies,
                top_level_count=len(comments),
                nested_reply_count=nested_replies,
                reply_batches=len(reply_batches),
                message="generating excel",
                is_final=False,
                comment_file=str(json_path),
                capture_source=source,
            )
            excel_ok, excel_error = _generate_excel(json_path, excel_path)
            if excel_ok:
                excel_file = str(excel_path)
            else:
                _write_capture_signal(
                    "capturing",
                    phase="generating_excel",
                    article="",
                    count=len(comments) + nested_replies,
                    top_level_count=len(comments),
                    nested_reply_count=nested_replies,
                    reply_batches=len(reply_batches),
                    message="excel generation failed",
                    is_final=False,
                    comment_file=str(json_path),
                    capture_source=source,
                    excel_error=excel_error,
                )

        phase = "finalizing" if source == "merged" else "capturing"
        signal_status = "capturing"
        _write_capture_signal(
            signal_status,
            phase=phase,
            article="",
            count=len(comments) + nested_replies,
            top_level_count=len(comments),
            nested_reply_count=nested_replies,
            reply_batches=len(reply_batches),
            message=f"comments saved via {source}",
            is_final=False,
            comment_file=str(json_path),
            capture_source=source,
            excel_file=excel_file,
            excel_error=excel_error,
        )

        return json_path

    except Exception as e:
        _log(f": {e}")
        return None


def _maybe_save_partial_comments(comment_id: str, data: dict, source_url: str, source: str,
                                 best_counts: dict, reply_batches: list) -> None:
    """Save the best-so-far snapshot so long-running reply fetches do not lose the run."""
    comments = data.get("elected_comment", [])
    if not isinstance(comments, list) or not comments:
        return

    total = data.get("elected_comment_total_cnt", 0)
    state = best_counts.setdefault(comment_id, {"count": 0, "saved_count": 0, "source": ""})
    count = len(comments)
    should_save = False

    if count > state.get("count", 0):
        should_save = True
    elif count == state.get("count", 0) and source == "reply_batch" and source != state.get("source"):
        should_save = True

    if not should_save:
        return

    snapshot = dict(data)
    if reply_batches:
        snapshot["_reply_batches"] = list(reply_batches)
    snapshot["_partial"] = True
    snapshot["_partial_source"] = source
    snapshot["_captured_count"] = count
    snapshot["_captured_total_hint"] = total

    saved = _save_comments(comment_id, snapshot, source_url, source=f"partial_{source}")
    if saved:
        state["count"] = count
        state["saved_count"] = count
        state["source"] = source


def _save_article(comment_id: str, data: dict, source_url: str) -> None:
    """?JSON ?"""
    try:
        OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
        ts = datetime.now().strftime("%Y%m%d_%H%M%S")
        filename = f"article_{comment_id}_{ts}.json"
        output = {
            "comment_id": comment_id,
            "capture_time": datetime.now().isoformat(),
            "source_url": source_url,
            "article": data,
        }
        article_path = OUTPUT_DIR / filename
        article_path.write_text(
            json.dumps(output, ensure_ascii=False, indent=2), "utf-8"
        )
        title = data.get("title", "")[:40]
        account = data.get("account_name", "")
        _log(f"??{filename}  [{account}] {title}")
        _write_capture_signal(
            "started",
            phase="article_detected",
            article=title,
            count=0,
            message="article detected",
            is_final=False,
            article_file=str(article_path),
            comment_id=comment_id,
        )
    except Exception as e:
        _log(f": {e}")


def _extract_comment_id_from_html(html: str) -> str:
    patterns = [
        r"comment_id\s*:\s*JsDecode\('([0-9]+)'\)",
        r'"comment_id"\s*:\s*"?([0-9]{6,})"?',
        r"'comment_id'\s*:\s*'([0-9]{6,})'",
        r"comment_id\s*=\s*['\"]([0-9]{6,})['\"]",
        r"window\.__cc_comment_id__\s*=\s*['\"]([0-9]{6,})['\"]",
    ]
    for pattern in patterns:
        m = re.search(pattern, html)
        if m:
            return m.group(1)
    return ""


def _make_fallback_identifier(source_url: str = "", article: dict | None = None) -> str:
    article = article or {}
    try:
        parsed = urlparse(source_url) if source_url else None
        params = parse_qs(parsed.query) if parsed else {}
    except Exception:
        params = {}

    biz = article.get("biz") or params.get("__biz", [""])[0]
    mid = article.get("mid") or params.get("mid", [""])[0] or params.get("appmsgid", [""])[0]
    idx = article.get("idx") or params.get("idx", [""])[0]

    biz = re.sub(r"[^A-Za-z0-9_-]", "", str(biz))
    mid = re.sub(r"[^A-Za-z0-9_-]", "", str(mid))
    idx = re.sub(r"[^A-Za-z0-9_-]", "", str(idx))

    parts = [part for part in [biz, mid, idx] if part]
    if parts:
        return "article_" + "_".join(parts)
    return "unknown"


def _update_config(appmsg_token: str, cookie: str, user_agent: str = "") -> None:
    global _last_config_update
    now = time.time()
    if now - _last_config_update < 5:
        return
    _last_config_update = now
    try:
        config = {}
        if CONFIG_PATH.exists():
            config = json.loads(CONFIG_PATH.read_text("utf-8"))
        config["wechat_appmsg_token"] = appmsg_token
        config["wechat_cookie"] = cookie
        if user_agent:
            config["wechat_user_agent"] = user_agent
        CONFIG_PATH.write_text(
            json.dumps(config, ensure_ascii=False, indent=4), "utf-8"
        )
    except Exception:
        pass


class CommentCapture:
    """?JS ?"""

    def __init__(self):
        self._cookie_jar = {}
        self._current_comment_id = ""
        self._current_article_title = ""
        self._reply_batches: list = []
        self._best_comment_counts: dict = {}
        self._latest_reply_progress: dict = {}
        _write_capture_signal("started", phase="ready", article="", count=0, message="capture addon loaded", is_final=False)
        _log("CommentCapture addon loaded")

    def request(self, flow: http.HTTPFlow) -> None:
        host = flow.request.pretty_host
        # Windows: wxa.wxs.qq.com, channels.weixin.qq.com
        if "mp.weixin.qq.com" not in host and "wxs.qq.com" not in host and "channels.weixin.qq.com" not in host:
            return

        #  JS
        if "/__comment_signal__" in flow.request.path:
            params = parse_qs(urlparse(flow.request.pretty_url).query)
            status = params.get("status", [""])[0]
            if status == "diagnostic":
                hooked = params.get("hooked", [""])[0]
                method = params.get("method", [""])[0]
                json_hooked = params.get("jsonHooked", [""])[0]
                _log(f"JS : hooked={hooked} method={method} jsonHooked={json_hooked}")
            elif status == "batch":
                collected = params.get("collected", [""])[0]
                total = params.get("total", [""])[0]
                new_in = params.get("newInBatch", [""])[0]
                cont = params.get("cont", [""])[0]
                _log(f": {collected}/{total} (+{new_in}) ={cont}")
                _write_capture_signal("capturing", phase="capturing_top", article=self._current_article_title, count=int(collected or 0), total_hint=int(total or 0), message=f"top-level comments {collected}/{total}", is_final=False)
            elif status == "all_done":
                collected = params.get("collected", [""])[0]
                total = params.get("total", [""])[0]
                _log(f"?? {collected}/{total}")
                _write_capture_signal("capturing", phase="finalizing", article=self._current_article_title, count=int(collected or 0), total_hint=int(total or 0), message="top-level capture finished, waiting for final merge", is_final=False)
            elif status == "fetching_page":
                p = lambda k: params.get(k, [""])[0]
                method = p("method")
                if method not in ("pending",):
                    _log(f": offset={p('offset')} method={method}")
            elif status == "vm_diag":
                count = params.get("count", [""])[0]
                vm0 = params.get("vm0", [""])[0]
                vm1 = params.get("vm1", [""])[0]
                _log(f"Vue vm  (showMoreReplies): count={count}")
                _log(f"  vm0: {vm0}")
                if vm1 and vm1 != "none":
                    _log(f"  vm1: {vm1}")
            elif status == "reply_fetch_start":
                count = params.get("count", [""])[0]
                _log(f": {count} ?")
                self._latest_reply_progress = {
                    "reply_targets_total": int(count or 0),
                    "reply_targets_done": 0,
                    "current_reply_cid": "",
                    "current_reply_fetched": 0,
                    "current_reply_target": 0,
                    "current_retry": 0,
                }
                _write_capture_signal("capturing", phase="capturing_replies", article=self._current_article_title, count=0, reply_targets_total=int(count or 0), reply_targets_done=0, current_reply_cid="", current_reply_fetched=0, current_reply_target=0, current_retry=0, message=f"reply capture started: 0/{count}", is_final=False)
            elif status == "reply_fetch_done":
                _log("?")
                if self._latest_reply_progress.get("reply_targets_total"):
                    self._latest_reply_progress["reply_targets_done"] = self._latest_reply_progress["reply_targets_total"]
                _write_capture_signal("capturing", phase="finalizing", article=self._current_article_title, count=0, reply_targets_total=self._latest_reply_progress.get("reply_targets_total"), reply_targets_done=self._latest_reply_progress.get("reply_targets_done"), current_reply_cid=self._latest_reply_progress.get("current_reply_cid"), current_reply_fetched=self._latest_reply_progress.get("current_reply_fetched"), current_reply_target=self._latest_reply_progress.get("current_reply_target"), current_retry=self._latest_reply_progress.get("current_retry"), message="reply capture done, waiting for final merge", is_final=False)
            elif status == "reply_progress":
                idx = params.get("idx", [""])[0]
                total = params.get("total", [""])[0]
                cid = params.get("cid", [""])[0]
                fetched = params.get("fetched", [""])[0]
                target = params.get("target", [""])[0]
                retry = params.get("retry", [""])[0]
                _log(f"reply_progress idx={idx}/{total} cid={cid} fetched={fetched}/{target} retry={retry}")
                self._latest_reply_progress = {
                    "reply_targets_total": int(total or 0),
                    "reply_targets_done": int(idx or 0),
                    "current_reply_cid": cid,
                    "current_reply_fetched": int(fetched or 0),
                    "current_reply_target": int(target or 0),
                    "current_retry": int(retry or 0),
                }
                _write_capture_signal("capturing", phase="capturing_replies", article=self._current_article_title, count=0, reply_targets_total=self._latest_reply_progress["reply_targets_total"], reply_targets_done=self._latest_reply_progress["reply_targets_done"], current_reply_cid=cid, current_reply_fetched=self._latest_reply_progress["current_reply_fetched"], current_reply_target=self._latest_reply_progress["current_reply_target"], current_retry=self._latest_reply_progress["current_retry"], message=f"reply progress {idx}/{total}", is_final=False)
            elif status == "reply_wait_timeout":
                cid = params.get("cid", [""])[0]
                retry = params.get("retry", [""])[0]
                fetched = params.get("fetched", [""])[0]
                target = params.get("target", [""])[0]
                _log(f"reply_wait_timeout cid={cid} retry={retry}")
                merged_progress = dict(self._latest_reply_progress)
                if cid:
                    merged_progress["current_reply_cid"] = cid
                merged_progress["current_retry"] = int(retry or merged_progress.get("current_retry") or 0)
                if fetched:
                    merged_progress["current_reply_fetched"] = int(fetched or 0)
                if target:
                    merged_progress["current_reply_target"] = int(target or 0)
                self._latest_reply_progress = merged_progress
                _write_capture_signal("capturing", phase="capturing_replies", article=self._current_article_title, count=0, reply_targets_total=self._latest_reply_progress.get("reply_targets_total"), reply_targets_done=self._latest_reply_progress.get("reply_targets_done"), current_reply_cid=self._latest_reply_progress.get("current_reply_cid"), current_reply_fetched=self._latest_reply_progress.get("current_reply_fetched"), current_reply_target=self._latest_reply_progress.get("current_reply_target"), current_retry=self._latest_reply_progress.get("current_retry"), message=f"reply wait timeout on {cid}", is_final=False)
            elif status == "reply_trigger":
                method = params.get("method", [""])[0]
                cid = params.get("cid", [""])[0]
                _log(f"? method={method} cid={cid}")
            elif status == "reply_batch":
                count = params.get("count", [""])[0]
                cont = params.get("cont", [""])[0]
                max_reply_id = params.get("maxReplyId", [""])[0]
                _log(f"? {count} ?cont={cont}")
                _write_capture_signal("capturing", phase="capturing_replies", article=self._current_article_title, count=int(count or 0), reply_targets_total=self._latest_reply_progress.get("reply_targets_total"), reply_targets_done=self._latest_reply_progress.get("reply_targets_done"), current_reply_cid=self._latest_reply_progress.get("current_reply_cid"), current_reply_fetched=self._latest_reply_progress.get("current_reply_fetched"), current_reply_target=self._latest_reply_progress.get("current_reply_target"), current_retry=self._latest_reply_progress.get("current_retry"), current_reply_batch=int(count or 0), current_reply_continue=(cont == '1'), current_max_reply_id=max_reply_id, message=f"reply batch size {count}", is_final=False)
            elif status == "page_url":
                _log(f"URL [{params.get('method', ['?'])[0]}]: {params.get('url', [''])[0]}")
            elif status == "page_resp":
                _log(f": {params.get('dump', [''])[0]}")
            elif status == "page_err":
                detail = params.get("detail", [""])[0]
                _log(f": {detail}")
            elif status and status != "h5ext_detected":
                detail = params.get("detail", [""])[0]
                _log(f"JS : {status}" + (f" {detail}" if detail else ""))
            flow.response = http.Response.make(
                200, b"", {"Content-Type": "image/gif"}
            )
            return

        #  JS ?
        if "/__article_exfil__" in flow.request.path:
            try:
                body = flow.request.get_text() or ""
                data = json.loads(body)
                source_url = data.get("article_url", "")
                raw = data.get("raw_data", {})
                comment_id = self._current_comment_id or _make_fallback_identifier(source_url, raw)
                self._current_article_title = (raw.get("title", "") or "")[:80]
                _save_article(comment_id, raw, source_url)
            except Exception as e:
                _log(f": {e}")
            flow.response = http.Response.make(200, b"", {"Content-Type": "application/json"})
            return

        #  JS ?
        if "/__comment_exfil__" in flow.request.path:
            try:
                body = flow.request.get_text() or ""
                data = json.loads(body)
                source_url = data.get("article_url", "")
                capture_source = data.get("capture_source", "js_inject")
                raw = data.get("raw_data", data)
                comment_id = self._current_comment_id or _make_fallback_identifier(source_url)

                if capture_source == "reply_batch":
                    # 
                    rl = raw.get("reply_list", {})
                    batch_list = rl.get("reply_list", []) if isinstance(rl, dict) else []
                    self._reply_batches.append(raw)
                    _log(f"? {len(batch_list)} ?( {len(self._reply_batches)} ?")
                    _maybe_save_partial_comments(
                        comment_id,
                        {
                            "elected_comment": raw.get("elected_comment", []),
                            "elected_comment_total_cnt": raw.get("elected_comment_total_cnt", 0),
                        },
                        source_url,
                        capture_source,
                        self._best_comment_counts,
                        self._reply_batches,
                    )

                elif raw.get("_merged", False):
                    # Merged comments + replies
                    comments = raw.get("elected_comment", [])
                    total = raw.get("elected_comment_total_cnt", "?")
                    _log(f": {len(comments)}/{total}={len(self._reply_batches)}")
                    # 
                    raw["_reply_batches"] = self._reply_batches
                    _save_comments(comment_id, raw, source_url, source="merged")
                    self._best_comment_counts[comment_id] = {
                        "count": len(comments),
                        "saved_count": len(comments),
                        "source": "merged",
                    }
                    # ?
                    self._reply_batches = []

                else:
                    # 
                    comments = raw.get("elected_comment", [])
                    total = raw.get("elected_comment_total_cnt", "?")
                    _log(f"?{len(comments)} ?( {total}) source={capture_source}")
                    _maybe_save_partial_comments(
                        comment_id,
                        raw,
                        source_url,
                        capture_source,
                        self._best_comment_counts,
                        self._reply_batches,
                    )

                flow.response = http.Response.make(
                    200, b'{"ok":1}', {"Content-Type": "application/json"}
                )
            except Exception as e:
                _log(f" JS : {e}")
                flow.response = http.Response.make(
                    200, b'{"ok":0}', {"Content-Type": "application/json"}
                )
            return

        #  cookie
        raw_cookie = flow.request.headers.get("Cookie", "")
        if raw_cookie:
            sep = ";" if ";" in raw_cookie else ","
            for part in raw_cookie.split(sep):
                part = part.strip()
                if "=" in part:
                    k, v = part.split("=", 1)
                    self._cookie_jar[k.strip()] = v.strip()

        #  appmsg_token
        url = flow.request.pretty_url
        parsed = urlparse(url)
        params = parse_qs(parsed.query)
        appmsg_token = ""
        if "appmsg_token" in params:
            appmsg_token = params["appmsg_token"][0]
        if not appmsg_token and flow.request.method == "POST":
            body = flow.request.get_text() or ""
            body_params = parse_qs(body)
            if "appmsg_token" in body_params:
                appmsg_token = body_params["appmsg_token"][0]

        if appmsg_token:
            merged_cookie = "; ".join(f"{k}={v}" for k, v in self._cookie_jar.items())
            ua = flow.request.headers.get("User-Agent", "")
            _update_config(appmsg_token, merged_cookie, ua)

    def response(self, flow: http.HTTPFlow) -> None:
        host = flow.request.pretty_host
        url = flow.request.pretty_url

        #  badjs ?
        if "badjs" in (host or "") or "report" in (host or ""):
            try:
                body = flow.request.get_text() or flow.response.get_text() or ""
                keywords = ["CC", "__cc_hooked__", "comment_injected",
                            "defineProperty", "invoke", "json_parse"]
                if any(kw in body for kw in keywords):
                    _log(f"[badjs] ? {body[:500]}")
            except Exception:
                pass

        #  JS ?res.wx.qq.com ?JS eui.js 
        # Mac  WebView ?HTML  JS ?
        if "res.wx.qq.com" in (host or "") and ".js" in url:
            if flow.response and flow.response.content:
                self._inject_js_into_resource(flow)

        # Windows: wxa.wxs.qq.com, channels.weixin.qq.com
        if "mp.weixin.qq.com" not in (host or "") and "wxs.qq.com" not in (host or "") and "channels.weixin.qq.com" not in (host or ""):
            return

        path = urlparse(url).path
        # Check content type for HTML injection
        content_type = flow.response.headers.get("content-type", "")
        _log(f"[resp] host={host} path={path} ct={content_type[:50]}")
        if "text/html" in content_type:
            if path == "/s":
                _log(f"[html] direct /s injection for {url[:80]}")
                self._inject_js(flow)
            else:
                body = flow.response.get_text() or ""
                _log(f"[html] non-/s page: path={path} bodyLen={len(body)} hasRich={'rich_media_content' in body} hasCid={'comment_id' in body}")
                if "rich_media_content" in body and "comment_id" in body:
                    _log(f"[html] fallback injection for {url[:80]}")
                    self._inject_js(flow)

        #  API ?URL 
        if "appmsg_comment" in url and "getcomment" in url:
            parsed_q = parse_qs(urlparse(url).query)
            _log(f"[] getcomment URL: " + " ".join(
                f"{k}={v[0]}" for k, v in parsed_q.items()
                if k in ("action","__biz","appmsgid","idx","comment_id","offset","limit",
                         "scene","subscene","comment_scene","send_time","sessionid","enterid")
            ))

        #  API ?HTTPS?
        if "appmsg_comment" in url:
            _log(f"[URL] {flow.request.method} {path} ( API  HTTPS!)")
            try:
                data = json.loads(flow.response.get_text())
                ret = data.get("base_resp", {}).get("ret", -1)
                if ret == 0:
                    parsed = urlparse(url)
                    params = parse_qs(parsed.query)
                    comment_id = params.get("comment_id", [""])[0] or _make_fallback_identifier(url)
                    _save_comments(comment_id, data, url, source="api_intercept")
                else:
                    _log(f" API : ret={ret}")
            except Exception as e:
                _log(f": {e}")

        # ?API 
        elif "getappmsgext" in url:
            try:
                data = json.loads(flow.response.get_text())
                stat = data.get("appmsgstat", {})
                if stat:
                    reads = stat.get("read_num", "?")
                    likes = stat.get("like_num", "?")
                    saves = stat.get("old_like_num", "?")
                    _log(f"? {reads} : {likes} : {saves}")
            except Exception:
                pass

    def _inject_js(self, flow: http.HTTPFlow) -> None:
        """?HTML ?JS ?"""
        try:
            html = flow.response.get_text() or ""
            if len(html) < 1000:
                return

            # ?HTML ?comment_id
            comment_id = _extract_comment_id_from_html(html)
            if comment_id:
                self._current_comment_id = comment_id
                _log(f"?comment_id: {self._current_comment_id}")
            else:
                _log("?HTML  comment_id?API/JS ")

            #  CSP ?
            for header in [
                "content-security-policy",
                "content-security-policy-report-only",
                "x-content-security-policy",
                "x-webkit-csp",
            ]:
                if header in flow.response.headers:
                    del flow.response.headers[header]

            # Set comment_id script
            cid_script = ""
            if self._current_comment_id:
                cid_script = f"window.__cc_comment_id__='{self._current_comment_id}';"
            inject_tag = f"<script type=\"text/javascript\">\n{cid_script}\n{INJECT_JS}\n</script>"

            if "</head>" in html:
                html = html.replace("</head>", inject_tag + "\n</head>", 1)
            elif "<body" in html:
                html = html.replace("<body", inject_tag + "\n<body", 1)
            else:
                html += inject_tag

            flow.response.set_text(html)
            _log(f"?JS (comment_id={self._current_comment_id or 'pending'})")

        except Exception as e:
            _log(f"JS : {e}")

    def _inject_js_into_resource(self, flow: http.HTTPFlow) -> None:
        """?JS ?HTML ?"""
        try:
            js_code = flow.response.get_text() or ""
            if len(js_code) < 100:
                return

            # JS  __comment_injected__ 
            inject_code = f"\n;/* cc_inject */\n{INJECT_JS}\n"
            flow.response.set_text(js_code + inject_code)

            # 
            for header in ["content-security-policy", "x-content-security-policy"]:
                if header in flow.response.headers:
                    del flow.response.headers[header]

            _log(f"?JS ? {flow.request.pretty_url.split('?')[0].split('/')[-1]}")
        except Exception as e:
            _log(f"JS : {e}")


addons = [CommentCapture()]

