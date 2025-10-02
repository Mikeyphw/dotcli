# frozen_string_literal: true
# typed: true

require 'json'
require 'sorbet-runtime'
require 'colorize'
require 'pathname'

INVENTORIES_PATH = File.expand_path('~/.config/inventories')

class InventoryManager # rubocop:disable Metrics/ClassLength,Style/Documentation
  extend T::Sig

  @debug = false
  class << self
    attr_accessor :debug
  end

  sig { returns(Pathname) }
  attr_reader :inventory_file_path

  sig { returns(String) }
  attr_reader :name

  sig { returns(T::Hash[String, Integer]) }
  attr_reader :inventory

  module Status
    ACTION_MODIFY = 0
    ACTION_REMOVE = 1
    ACTION_CLEAR = 2
    ACTION_ADD = 3
  end

  sig { params(parsed_json: T::Hash[String, Integer], file_path: Pathname).void }
  def initialize(parsed_json:, file_path:)
    @inventory_file_path = T.let(file_path, Pathname)
    @name = @inventory_file_path.basename.sub_ext('').to_s
    @inventory = T.let(parsed_json, T::Hash[String, Integer])
    @item_actions = T.let([
                            [InventoryManager::Status::ACTION_MODIFY, '🔧 Modify item quantity'],
                            [InventoryManager::Status::ACTION_REMOVE, '🗑️ Remove item from inventory'],
                            [InventoryManager::Status::ACTION_CLEAR, '🧹 Clear item quantity']
                          ], T::Array[[Integer, String]])

    puts "[DEBUG] Initialized InventoryManager for '#{@name}'".light_blue if InventoryManager.debug
    puts "[DEBUG] Inventory contents: #{@inventory.inspect}".light_blue if InventoryManager.debug
  end

  def save_inventory
    puts "[DEBUG] Saving inventory to #{@inventory_file_path}".light_blue if InventoryManager.debug
    File.write(@inventory_file_path, JSON.pretty_generate(@inventory))
  end

  sig { params(item: String, quantity: Integer).void }
  def add_item(item, quantity)
    puts "[DEBUG] Attempting to add item '#{item}' with quantity #{quantity}".light_blue if InventoryManager.debug
    if @inventory.key?(item)
      puts "⚠️ '#{item}' already exists.".yellow
    else
      @inventory[item] = quantity
      puts "✔ Added '#{item}' (#{quantity}).".green
    end
  end

  sig { params(item: String).void }
  def remove_item(item)
    puts "[DEBUG] Attempting to remove item '#{item}'".light_blue if InventoryManager.debug
    return unless InventoryManager.input_confirmation("Remove '#{item}'?")

    @inventory.delete(item)
    puts "✘ Removed '#{item}'.".red
  end

  sig { params(item: String).void }
  def change_item_quantity(item)
    puts "[DEBUG] Changing quantity for item '#{item}'".light_blue if InventoryManager.debug
    puts "Current quantity of '#{item}': #{@inventory[item]}".bold
    new_quantity = InventoryManager.input_string(input_phrase: 'Enter new quantity', is_number: true)
    @inventory[item] = new_quantity.to_i
    puts "✔ Updated '#{item}' to #{new_quantity}.".green
  end

  sig { params(item: String).void }
  def clear_item(item)
    puts "[DEBUG] Clearing quantity for item '#{item}'".light_blue if InventoryManager.debug
    return unless InventoryManager.input_confirmation("Clear quantity of '#{item}'?")

    @inventory[item] = 0
    puts "✔ Cleared '#{item}'.".green
  end

  sig { params(action_id: Integer, item: String, quantity: T.nilable(Integer)).returns(T::Boolean) }
  def action_run_successfuly?(action_id, item, quantity = nil)
    if InventoryManager.debug
      puts "[DEBUG] Running action #{action_id} for item '#{item}' with quantity #{quantity}".light_blue
    end
    case action_id
    when InventoryManager::Status::ACTION_MODIFY
      change_item_quantity(item)
    when InventoryManager::Status::ACTION_CLEAR
      clear_item(item)
    when InventoryManager::Status::ACTION_REMOVE
      remove_item(item)
    when InventoryManager::Status::ACTION_ADD
      add_item(item, T.must(quantity))
    else
      puts '✘ Unknown action.'.red
      return false
    end

    save_inventory
    true
  end

  sig { params(item: String, quantity: Integer).returns(T::Boolean) }
  def add_action_run_successfuly?(item:, quantity:)
    action_run_successfuly?(Status::ACTION_ADD, item, quantity)
  end

  sig { params(item: String).void }
  def choose_item_action(item)
    puts "[DEBUG] Choosing action for item '#{item}'".light_blue if InventoryManager.debug
    loop do
      puts "\n📦 '#{item}': #{@inventory[item]} unit(s)".bold
      options = T.let([], T::Array[String])
      @item_actions.each_with_index { |(_, desc), i| options[i] = "[#{i}] - #{desc}" }
      action_id = InventoryManager.choose_list_entry(options: options, input_phrase: 'Choose an action'.cyan,
                                                     title: nil)
      if action_id.nil?
        puts '↩️ Back to inventory.'.blue
        return
      end
      action = @item_actions.find { |a| a[0] == action_id }
      next unless action

      action_run_successfuly?(action[0], item)
      return if action[0] == InventoryManager::Status::ACTION_REMOVE
    end
  end

  sig do
    params(options: T::Array[String], input_phrase: String, title: T.nilable(String), addition_option: T::Boolean,
           removal_option: T::Boolean).returns(T.nilable(Integer))
  end
  def self.choose_list_entry(options:, input_phrase:, title:, addition_option: false, removal_option: false)
    puts "[DEBUG] Displaying options: #{options.inspect}".light_blue if debug
    puts "[DEBUG] Addition option: #{addition_option}, Removal option: #{removal_option}".light_blue if debug

    puts title
    options.each { |option| puts option }
    puts "\n📋 Options:".bold if addition_option || removal_option
    puts '[a] - ➕ Add new' if addition_option
    puts '[r] - 🗑️ Remove' if removal_option
    loop do
      print "\n#{input_phrase}. Or 'q' to cancel: "
      index = $stdin.gets.chomp.downcase
      puts "[DEBUG] User input: #{index}".light_blue if debug

      return nil if index == 'q'
      return -1 if addition_option && index == 'a'
      return -2 if removal_option && index == 'r'

      begin
        index = Integer(index)
        is_empty = T.must(options[0]).match?(/empty/)
        return index if !is_empty && index >= 0 && index < options.length

        puts 'Invalid option.'.yellow
      rescue ArgumentError
        puts "Enter a valid entry or 'q'.".yellow
      end
    end
  end

  sig { params(name: String).returns(T::Boolean) }
  def self.is_valid_filename(name) # rubocop:disable Naming/PredicatePrefix,Naming/PredicateMethod
    return false if name.length > 255
    return false if !!(name =~ %r{[<>:"/\\|?*\x00-\x1F]}) # rubocop:disable Style/DoubleNegation

    reserved = %w[
      CON PRN AUX NUL
      COM1 COM2 COM3 COM4 COM5 COM6 COM7 COM8 COM9
      LPT1 LPT2 LPT3 LPT4 LPT5 LPT6 LPT7 LPT8 LPT9
    ]
    !reserved.include?(name.upcase)
  end

  sig { params(input_phrase: String, is_number: T::Boolean).returns(T.nilable(String)) }
  def self.input_string(input_phrase:, is_number:)
    puts "[DEBUG] Prompting for input: #{input_phrase}, expecting number: #{is_number}".light_blue if debug
    loop do
      print "\n#{input_phrase} (or 'q' to cancel): "
      user_input = $stdin.gets.chomp
      puts "[DEBUG] Received input: #{user_input}".light_blue if debug

      if user_input.downcase == 'q'
        puts 'Cancelled'.yellow
        return nil
      end
      if is_number
        begin
          return user_input if Integer(user_input) >= 0

          puts 'Enter a non-negative number.'.yellow
        rescue ArgumentError
          puts 'Invalid number.'.yellow
        end
      else
        return user_input if InventoryManager.is_valid_filename(user_input)

        puts 'Invalid name.'.yellow
      end
    end
  end

  sig { params(input_phrase: String).returns(T::Boolean) }
  def self.input_confirmation(input_phrase)
    puts "[DEBUG] Prompting for confirmation: #{input_phrase}".light_blue if debug
    loop do
      print "\n#{input_phrase} [y/n]: "
      user_input = $stdin.gets.chomp.strip.downcase
      puts "[DEBUG] Received confirmation input: #{user_input}".light_blue if debug

      return true if user_input.empty? || user_input == 'y'
      return false if user_input == 'n'

      puts "Enter 'y(or press Enter)' or 'n'.".yellow
    end
  end
end
