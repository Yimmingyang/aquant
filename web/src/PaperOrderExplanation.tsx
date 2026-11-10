export type PaperOrderLike = {
  status?: string | null;
  rejection_reason?: string | null;
  reason?: string | null;
  side?: string | null;
};
type Meaning = { title: string; reason: string };
const meanings: Record<string, Meaning> = {};
function add(codes: string[], title: string, reason: string) {
  for (const code of codes) meanings[code] = { title, reason };
}
add(['four-manager cutover: obsolete planner intent quarantined'], '切换系统，旧订单已撤销', '切换到四经理独立执行时，旧系统生成、尚未成交的订单被统一撤销，避免继续按旧规则交易；这不表示该股票被判定为不合格。');
add(['policy_revalidation_required'], '旧规则订单需重新评估', '这笔订单按旧规则生成，不能直接用于调整后的系统，必须重新评估入场条件。');
add(['entry_chase_limit','chase exceeds 3 percent'], '涨幅超过追价上限', '当前执行价相对原信号参考价上涨超过允许的追价幅度（3%），系统没有继续追高买入。');
add(['entry_below_frozen_stop'], '价格已跌破原止损线', '准备买入时，价格已到达或跌破该笔计划的止损线，原入场条件已失效。');
add(['entry_above_frozen_take'], '价格已到达原止盈目标', '准备买入时，价格已到达或超过原止盈目标，系统不再按这笔旧计划买入。');
add(['entry_signal_expired','manager_completed_signal_expired'], '买入信号已过期', '这笔买入计划使用的日线信号已经过期，不能沿用旧信号继续买入。');
add(['entry_signal_date_unknown'], '无法确认信号日期', '缺少可核验的信号日期，无法判断这笔买入计划是否仍然有效。');
add(['entry_missing_frozen_risk'], '原计划风险条件不完整', '这笔计划的参考价、止损线或止盈目标缺失或不合理，无法完成买入前风险检查。');
add(['insufficient_cash_at_fill'], '成交所需现金不足', '按当前价格和交易费用计算，账户可用现金不足以完成这笔买入。');
add(['manager has insufficient own cash'], '所属经理可用资金不足', '所属经理的可用资金不足，不能借用其他经理或遗留账户的资金买入。');
add(['account_cash_or_gross_cap'], '现金或总仓位限制未通过', '账户剩余现金不足，或本笔买入会超过总仓位上限；原记录未进一步区分是哪一项。');
add(['account gross exposure cap'], '总仓位额度不足', '计入已有持仓和待执行买单后，本笔买入超过账户允许的总仓位额度。');
add(['account cash reserve','minimum public reserve unavailable'], '现金安全余量不足', '本笔买入会占用必须保留的账户现金，未通过现金底线检查。');
add(['holdings_cap','max_holdings'], '持股数量达到上限', '账户持有的股票种类已达到允许上限，本笔不能再新增股票。');
add(['symbol_cap'], '单只股票仓位超限', '合并所有经理对这只股票的持仓和待执行买单后，本笔买入会超过单股仓位上限。');
add(['industry_cap'], '同一行业持股数超限', '计入本笔买入后，同一行业持有的股票种类会超过允许上限。');
add(['sleeve_cap'], '科技或防御方向额度超限', '本笔买入会超过所属科技或防御方向的仓位上限；这不是股票本身的技术信号不合格。');
add(['industry_unknown'], '股票行业资料不完整', '无法确认这只股票的行业归属，不能完成成交前的行业与方向额度检查。');
add(['drawdown_latched','post_reservation_drawdown_stop'], '组合回撤已触发买入限制', '账户回撤检查未通过，系统限制新增买入，不能为了成交绕过组合风险控制。');
add(['valuation_unverified'], '账户持仓估值未核实', '部分持仓缺少可用的新鲜行情，无法可靠计算账户权益和仓位，暂不放行新增买入。');
add(['ledger_adjustment_review'], '账本变动需要核对', '账户出现需要核对的账本变动，确认现金、持仓与成交一致前不放行新增买入。');
add(['stale/future/invalid quote','stale_quote','quote_stale','execution_price_unavailable','invalid_execution_price'], '行情或执行价格不可用', '这次行情过期、时间异常或价格无效，无法用它确认可成交价格。');
add(['pending_market_unverified','current_execution_context_required'], '成交前行情核验不完整', '未能完成当前订单或其他待执行买单的行情核验，不能确认整批订单仍满足风险限制。');
add(['completed_daily_missing','entry_completed_daily_missing'], '缺少上一交易日完整日线', '缺少与信号日期对应的完整日线，无法核实原策略条件，系统没有用盘中半天数据代替。');
add(['suspended'], '股票停牌，无法成交', '股票处于停牌状态，模拟系统不假定停牌期间可以成交。');
add(['suspended_or_unknown'], '停牌或交易状态未确认', '股票可能停牌，或当前交易状态、成交量资料不足，暂不能确认可交易。');
add(['price_limit_unknown','execution_constraints_unavailable'], '涨跌停或交易限制资料不足', '缺少可核验的涨跌停价格或停牌资料，系统不能假定这笔订单可以成交。');
add(['limit_up_buy_blocked'], '涨停状态下未模拟买入', '当前执行价达到涨停价，模拟系统不假定能够排队买入。');
add(['limit_down_sell_blocked'], '跌停状态下未模拟卖出', '当前执行价达到跌停价，模拟系统不假定能够排队卖出。');
add(['price_limit'], '涨跌停限制未通过', '买入时达到涨停限制，或卖出时达到跌停限制，模拟系统未假定能够成交。');
add(['t_plus_one_blocked','t_plus_one_or_missing_position','sell exceeds own T+1 lots'], '所属批次可卖数量不足', '这位经理名下符合 T+1 的可卖数量不足，或缺少对应持仓；不能卖出当日买入批次，也不能借用其他经理的持仓。');
add(['fill_exceeds_frozen_reservation','fill exceeds fee-inclusive reservation'], '成交成本超过预留资金', '按当前执行价、滑点和费用计算，成本超过这笔订单原先预留的额度，系统中止成交。');
add(['missing reservation or unsupported partial fill','missing manager reservation','missing sell ownership reservation','authoritative order identity/status changed','authoritative manager/version/decision identity changed','duplicate replay detected inconsistent ledger','authoritative fill missing','legacy fill frozen contract mismatch','legacy exit contract differs from immutable baseline','historical fills cannot acquire new-manager ownership'], '订单或持仓归属需要核对', '订单、预留额度、持仓批次或账本记录未通过一致性检查，系统没有继续执行。');
add(['invalid_equity','post_reservation_equity_invalid','invalid fill economics'], '账户或成交数值异常', '账户权益或成交金额的校验未通过，需要核实原始记录，不能据此继续交易。');
add(['repair remains watch-only without verified operating evidence'], '修复策略缺少已核验经营证据', '形态条件不足以单独触发买入；尚无符合要求的已核验经营事实，这只股票继续留在观察阶段。');

function normalizeStatus(status?: string | null) {
  return ({已成交:'filled',已取消:'cancelled',已拒绝:'rejected',待执行:'pending'} as Record<string,string>)[status || ''] || status || '';
}
export function describePaperOrder(order: PaperOrderLike) {
  const status=normalizeStatus(order.status);
  const statusLabel=({filled:'已成交',cancelled:'已取消',canceled:'已取消',rejected:'已拒绝',planned:'待执行',pending:'待执行'} as Record<string,string>)[status] || '状态待核对';
  const rawReason=(order.rejection_reason || '').trim();
  const code=rawReason.replace(/^manager_(?:fill_preflight|execution)_[A-Za-z]+:\s*/, '');
  let meaning=meanings[code];
  if(status==='filled')meaning={title:'已模拟成交',reason:'这笔订单已完成模拟成交，实际成交价格、数量和费用以成交记录为准。'};
  if(!meaning) {
    const human=/[\u3400-\u9fff]/.test(rawReason) && !/[a-zA-Z_]/.test(rawReason);
    meaning=human ? {title:'执行说明',reason:rawReason} : status==='planned'||status==='pending' ? {title:'等待盘中执行条件',reason:rawReason?'系统记录了尚未解释的等待原因，具体原因需要核查。':'订单已生成，等待交易时段内的有效行情与成交前检查。'} : status==='cancelled'||status==='canceled' ? {title:'订单已撤销',reason:rawReason?'订单已取消，但原记录中的具体原因尚未解释，需要核查。':'订单已取消，原记录未提供具体取消原因。'} : {title:'具体原因待核查',reason:rawReason?'系统返回了尚未解释的拦截原因，具体原因需要核查。':'原记录没有提供明确的执行原因，不能据此判断是策略、资金还是行情问题。'};
  }
  const nextStep=status==='filled'?'查看成交明细；后续持仓按所属批次的退出规则管理。':status==='cancelled'||status==='canceled'?'这笔旧订单不会继续执行；只有后续重新满足条件，系统才可能生成新订单。':status==='rejected'?'这笔订单已终止，不会自动重试；后续只有重新满足策略与风控条件，才可能生成新订单。':status==='planned'||status==='pending'?'订单仍待执行；后续调度会重新检查行情和风控，通过才可能成交，也可能因信号过期被取消。':'先核对原始订单状态，不能把它当作已成交或仍会执行的订单。';
  return {statusLabel,title:meaning.title,reason:meaning.reason,nextStep,rawReason};
}
export function PaperOrderExplanation({order}:{order:PaperOrderLike}) {
  const d=describePaperOrder(order);
  return <div style={{whiteSpace:'normal',overflowWrap:'anywhere',lineHeight:1.7}}>
    <strong>{d.title}</strong>
    <p style={{margin:'6px 0'}}>{d.reason}</p>
    <p style={{margin:'6px 0'}}><b>后续：</b>{d.nextStep}</p>
    <details><summary style={{cursor:'pointer'}}>查看选股依据与原始记录</summary>
      <div style={{whiteSpace:'pre-wrap',overflowWrap:'anywhere',paddingTop:8}}>
        <p>原始状态：{order.status || '未记录'}</p>
        {d.rawReason && <p>原始原因码：{d.rawReason}</p>}
        <p>策略依据 / 原始说明：{order.reason || '未记录'}</p>
      </div>
    </details>
  </div>;
}
